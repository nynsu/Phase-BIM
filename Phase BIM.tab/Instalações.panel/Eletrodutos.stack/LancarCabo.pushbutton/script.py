# -*- coding: utf-8 -*-
#
# Phase BIM - Revit pyRevit Extension
# Copyright (C) 2026 Nynsu
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# SPDX-License-Identifier: GPL-3.0-or-later
"""Lançar Cabo - lança cabos manualmente (tipo de condutor, bitola e quantidade de vias)
em eletrodutos selecionados e na rede conectada, com inspeção e limpeza de cabos existentes."""

import math
import re

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

import System
from System.Collections.Generic import List
from System.Windows import Visibility
from System.Windows.Input import Key
from pyrevit import revit, DB, UI, forms
import os, sys
_p = os.path.dirname(__file__)
while _p and not os.path.exists(os.path.join(_p, 'lib', 'phase_ui.py')):
    _np = os.path.dirname(_p)
    if _np == _p: break
    _p = _np
if os.path.exists(os.path.join(_p, 'lib', 'phase_ui.py')) and os.path.join(_p, 'lib') not in sys.path:
    sys.path.insert(0, os.path.join(_p, 'lib'))
import phase_ui
phase_ui.instalar_alertas()
from Autodesk.Revit.Exceptions import OperationCanceledException

doc = revit.doc
uidoc = revit.uidoc

try:
    text_type = unicode  # noqa: F821
except NameError:
    text_type = str

NOME_FERRAMENTA = u'Lançar Cabo em Eletrodutos'
PARAM_TIPO_CONDUTOR = u'Tipo de Condutor'

TIPOS_CABO_PADRAO = [
    u'CABO PP SUBMERSÍVEL, HEPR, 0,6/1 kV 2 CONDUTORES',
    u'CABO PP SUBMERSÍVEL, HEPR, 0,6/1 kV 3 CONDUTORES',
    u'CABO PP SUBMERSÍVEL, HEPR, 0,6/1 kV 4 CONDUTORES',
    u'CABO UNIPOLAR, HEPR, 0,6/1 kV',
    u'CABO UNIPOLAR, PVC, 450/750 V',
    u'CABO SOLAR UNIPOLAR, 1,8 kV CC',
]

BITOLAS_PADRAO = [1.5, 2.5, 4.0, 6.0, 10.0, 16.0, 25.0, 35.0, 50.0, 70.0, 95.0, 120.0]

# Diâmetros externos típicos (mm) para cabos 0,6/1 kV (conservador) e série comercial de eletrodutos
DIAM_EXT_UNIPOLAR_MM = [
    (1.5, 4.8), (2.5, 5.2), (4.0, 5.8), (6.0, 6.4), (10.0, 7.8), (16.0, 9.2),
    (25.0, 11.2), (35.0, 12.6), (50.0, 14.4), (70.0, 16.4), (95.0, 18.8),
    (120.0, 20.8), (150.0, 23.0), (185.0, 25.4), (240.0, 28.6),
]

DUTOS_COMERCIAIS_MM = [
    (u'16 mm (3/8")', 13.0),
    (u'20 mm (1/2")', 16.4),
    (u'25 mm (3/4")', 21.2),
    (u'32 mm (1")', 27.0),
    (u'40 mm (1 1/4")', 35.2),
    (u'50 mm (1 1/2")', 41.2),
    (u'60 mm (2")', 52.8),
    (u'75 mm (2 1/2")', 66.6),
    (u'85 mm (3")', 78.0),
    (u'110 mm (4")', 100.0),
]


def to_text(v):
    if v is None:
        return u''
    if isinstance(v, text_type):
        return v
    try:
        return text_type(v)
    except Exception:
        return str(v)


def eid_value(eid):
    if eid is None:
        return -1
    if hasattr(eid, 'Value'):
        return int(eid.Value)
    return int(eid.IntegerValue)


def valor_numero(texto):
    t = to_text(texto).strip().replace(u',', u'.')
    if not t:
        return None
    try:
        return float(t)
    except Exception:
        return None


def erro_amigavel(ex):
    return to_text(ex) or u'Erro inesperado.'


class FiltroEletroduto(UI.Selection.ISelectionFilter):
    def AllowElement(self, elem):
        try:
            return (elem is not None and elem.Category is not None
                    and eid_value(elem.Category.Id) == int(DB.BuiltInCategory.OST_Conduit))
        except Exception:
            return False

    def AllowReference(self, reference, position):
        return False


def _eh_param_bitola_fase_a(nome):
    n = to_text(nome).strip()
    return n.endswith(u'mm²_Fase A') or n.endswith(u'mm2_Fase A')


def _extrair_numero_bitola(nome_param):
    m = re.search(r'(\d+(?:[.,]\d+)?)', to_text(nome_param))
    if not m:
        return 9999.0
    try:
        return float(m.group(1).replace(u',', u'.'))
    except Exception:
        return 9999.0


def _ler_qtd_parametro(p):
    if p is None or not p.HasValue:
        return None
    try:
        if p.StorageType == DB.StorageType.Integer:
            return float(p.AsInteger())
        if p.StorageType == DB.StorageType.Double:
            return float(p.AsDouble())
        if p.StorageType == DB.StorageType.String:
            return valor_numero(p.AsString())
    except Exception:
        return None
    return None


def _nomes_param_secao_fase_a(secao):
    virg_1 = u'{:.1f}'.format(float(secao)).replace(u'.', u',')
    cands = [
        u'{}mm²_Fase A'.format(virg_1),
        u'{} mm²_Fase A'.format(virg_1),
    ]
    if abs(float(secao) - round(float(secao))) < 1e-6:
        inteiro = to_text(int(round(float(secao))))
        cands.append(u'{}mm²_Fase A'.format(inteiro))
        cands.append(u'{} mm²_Fase A'.format(inteiro))
    return cands


def _localizar_param(el, nomes):
    tipo = doc.GetElement(el.GetTypeId())
    for holder in (el, tipo):
        if holder is None:
            continue
        for nome in nomes:
            p = holder.LookupParameter(nome)
            if p is not None:
                return p
    return None


def _conectores_elemento(el):
    cm = getattr(el, 'ConnectorManager', None)
    if cm is None:
        mep = getattr(el, 'MEPModel', None)
        if mep is not None:
            cm = getattr(mep, 'ConnectorManager', None)
    if cm is None:
        return []
    conns = getattr(cm, 'Connectors', None)
    return list(conns) if conns is not None else []


def expandir_rede_eletrodutos(eletrodutos_iniciais):
    cat_conduit = int(DB.BuiltInCategory.OST_Conduit)
    cat_fitting = int(DB.BuiltInCategory.OST_ConduitFitting)
    visitados = set()
    fila = []
    resultado = []
    res_ids = set()

    for el in eletrodutos_iniciais:
        eid = eid_value(el.Id)
        if eid not in visitados:
            visitados.add(eid)
            fila.append(el)
            if el.Category is not None and eid_value(el.Category.Id) == cat_conduit:
                res_ids.add(eid)
                resultado.append(el)

    idx = 0
    while idx < len(fila):
        atual = fila[idx]
        idx += 1
        for conn in _conectores_elemento(atual):
            refs = getattr(conn, 'AllRefs', None)
            if refs is None:
                continue
            for ref_conn in refs:
                owner = getattr(ref_conn, 'Owner', None)
                if owner is None or owner.Category is None:
                    continue
                oid = eid_value(owner.Id)
                if oid in visitados:
                    continue
                cat_id = eid_value(owner.Category.Id)
                if cat_id not in (cat_conduit, cat_fitting):
                    continue
                visitados.add(oid)
                fila.append(owner)
                if cat_id == cat_conduit and oid not in res_ids:
                    res_ids.add(oid)
                    resultado.append(owner)

    return resultado


def descobrir_catalogo_projeto():
    """Lê do projeto as bitolas (*mm²_Fase A) e tipos de condutor já usados nos eletrodutos."""
    bitolas_map = {}   # nome_param -> valor_float
    tipos_usados = []
    tipos_set = set()

    eletrodutos = (DB.FilteredElementCollector(doc)
                   .OfCategory(DB.BuiltInCategory.OST_Conduit)
                   .WhereElementIsNotElementType())

    amostras = 0
    for el in eletrodutos:
        if not bitolas_map:
            for p in el.Parameters:
                try:
                    nome = to_text(p.Definition.Name).strip()
                    if _eh_param_bitola_fase_a(nome):
                        bitolas_map[nome] = _extrair_numero_bitola(nome)
                except Exception:
                    pass
        p_tipo = _localizar_param(el, [PARAM_TIPO_CONDUTOR])
        if p_tipo is not None and p_tipo.HasValue:
            txt = to_text(p_tipo.AsString()).strip()
            if txt and txt not in tipos_set:
                tipos_set.add(txt)
                tipos_usados.append(txt)
        amostras += 1
        if amostras >= 200 and bitolas_map:
            break

    if bitolas_map:
        bitolas = sorted(
            [(nome, val) for nome, val in bitolas_map.items()],
            key=lambda x: (x[1], x[0])
        )
    else:
        bitolas = [(u'{}mm²_Fase A'.format(u'{:.1f}'.format(b).replace(u'.', u',')), b)
                   for b in BITOLAS_PADRAO]

    tipos = []
    seen = set()
    for t in tipos_usados + TIPOS_CABO_PADRAO:
        if t and t not in seen:
            seen.add(t)
            tipos.append(t)

    return bitolas, tipos


class LinhaCaboExistente(object):
    def __init__(self, parametro, vias, tipo_condutor, qtd_eletrodutos):
        self.Parametro = parametro
        self.Vias = vias
        self.TipoCondutor = tipo_condutor
        self.QtdEletrodutos = qtd_eletrodutos


def inspecionar_cabos_eletrodutos(eletrodutos):
    """Agrupa os cabos já lançados (*mm²_Fase A > 0 e Tipo de Condutor) nos eletrodutos."""
    grupos = {}  # (nome_param, vias_txt, tipo_txt) -> count
    tipos_sem_bitola = {}

    for el in eletrodutos:
        p_tipo = _localizar_param(el, [PARAM_TIPO_CONDUTOR])
        tipo_txt = (to_text(p_tipo.AsString()).strip()
                    if p_tipo is not None and p_tipo.HasValue else u'') or u'(sem tipo)'
        achou_bitola = False
        for p in el.Parameters:
            try:
                nome = to_text(p.Definition.Name).strip()
                if not _eh_param_bitola_fase_a(nome):
                    continue
                val = _ler_qtd_parametro(p)
                if val is not None and val > 0:
                    achou_bitola = True
                    vias_txt = to_text(int(round(val))) if abs(val - round(val)) < 1e-6 else u'{:.1f}'.format(val).replace(u'.', u',')
                    chave = (nome, vias_txt, tipo_txt)
                    grupos[chave] = grupos.get(chave, 0) + 1
            except Exception:
                continue
        if not achou_bitola and tipo_txt != u'(sem tipo)':
            tipos_sem_bitola[tipo_txt] = tipos_sem_bitola.get(tipo_txt, 0) + 1

    linhas = []
    for (nome, vias_txt, tipo_txt), qtd_el in sorted(
        grupos.items(), key=lambda item: (_extrair_numero_bitola(item[0][0]), item[0][0], item[0][1])
    ):
        linhas.append(LinhaCaboExistente(nome, vias_txt, tipo_txt, u'{} eletroduto(s)'.format(qtd_el)))
    for tipo_txt, qtd_el in sorted(tipos_sem_bitola.items()):
        linhas.append(LinhaCaboExistente(u'(apenas Tipo)', u'—', tipo_txt, u'{} eletroduto(s)'.format(qtd_el)))
    return linhas


def limpar_cabos_eletrodutos(eletrodutos, nome_param=None):
    """Zera um parâmetro específico '*mm²_Fase A' (se nome_param informado) ou todos + Tipo de Condutor."""
    t = DB.Transaction(doc, u'{} - Limpar Cabos'.format(NOME_FERRAMENTA))
    t.Start()
    zerados = 0
    try:
        for el in eletrodutos:
            if nome_param:
                p = _localizar_param(el, [nome_param])
                if p is not None and not p.IsReadOnly:
                    if _zerar_parametro(p):
                        zerados += 1
            else:
                for p in el.Parameters:
                    try:
                        nome = to_text(p.Definition.Name).strip()
                        if _eh_param_bitola_fase_a(nome) and not p.IsReadOnly:
                            val = _ler_qtd_parametro(p)
                            if val is not None and val > 0:
                                if _zerar_parametro(p):
                                    zerados += 1
                    except Exception:
                        continue
                p_tipo = _localizar_param(el, [PARAM_TIPO_CONDUTOR])
                if p_tipo is not None and not p_tipo.IsReadOnly:
                    if to_text(p_tipo.AsString()).strip():
                        if p_tipo.Set(u''):
                            zerados += 1
        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou a limpeza dos cabos.')
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return zerados


def _zerar_parametro(p):
    try:
        if p.StorageType == DB.StorageType.Integer:
            return bool(p.Set(0))
        if p.StorageType == DB.StorageType.Double:
            return bool(p.Set(0.0))
        if p.StorageType == DB.StorageType.String:
            return bool(p.Set(u''))
    except Exception:
        return False
    return False


def gravar_cabo_eletrodutos(eletrodutos, nome_param, secao_val, qtd_vias, tipo_condutor, limpar_existentes=False):
    cands = [nome_param] + _nomes_param_secao_fase_a(secao_val)
    t = DB.Transaction(doc, NOME_FERRAMENTA)
    t.Start()
    atualizados = 0
    zerados = 0
    problemas = []
    try:
        for el in eletrodutos:
            p_sec = _localizar_param(el, cands)
            if p_sec is None:
                problemas.append(u'Parâmetro "{}" não encontrado no eletroduto {}.'.format(nome_param, eid_value(el.Id)))
                continue
            if p_sec.IsReadOnly:
                problemas.append(u'Parâmetro "{}" é somente leitura no eletroduto {}.'.format(nome_param, eid_value(el.Id)))
                continue

            if limpar_existentes:
                for p in el.Parameters:
                    try:
                        n = to_text(p.Definition.Name).strip()
                        if _eh_param_bitola_fase_a(n) and n != to_text(p_sec.Definition.Name).strip() and not p.IsReadOnly:
                            val = _ler_qtd_parametro(p)
                            if val is not None and val > 0 and _zerar_parametro(p):
                                zerados += 1
                    except Exception:
                        continue

            if p_sec.StorageType == DB.StorageType.Integer:
                ok = p_sec.Set(int(qtd_vias))
            elif p_sec.StorageType == DB.StorageType.Double:
                ok = p_sec.Set(float(qtd_vias))
            else:
                ok = p_sec.Set(to_text(qtd_vias))
            if not ok:
                problemas.append(u'Revit recusou o valor {} em "{}".'.format(qtd_vias, p_sec.Definition.Name))
                continue

            if tipo_condutor:
                p_tipo = _localizar_param(el, [PARAM_TIPO_CONDUTOR])
                if p_tipo is not None and not p_tipo.IsReadOnly:
                    p_tipo.Set(tipo_condutor)

            atualizados += 1

        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou o lançamento dos cabos.')
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return atualizados, zerados, problemas


def selecionar_eletrodutos_revit(usar_rede, prompt):
    try:
        refs = uidoc.Selection.PickObjects(
            UI.Selection.ObjectType.Element,
            FiltroEletroduto(),
            prompt
        )
    except Exception as ex:
        if OperationCanceledException is not None and isinstance(ex, OperationCanceledException):
            return None
        if 'cancel' in to_text(ex).lower() or 'abort' in to_text(ex).lower():
            return None
        raise

    if not refs:
        return None

    vistos = set()
    iniciais = []
    for r in refs:
        el = doc.GetElement(r.ElementId)
        if el is not None:
            eid = eid_value(el.Id)
            if eid not in vistos:
                vistos.add(eid)
                iniciais.append(el)

    if not iniciais:
        return None
    if usar_rede:
        return expandir_rede_eletrodutos(iniciais)
    return iniciais


class JanelaLancarCabo(forms.WPFWindow):
    def __init__(self, bitolas, tipos, estado=None):
        forms.WPFWindow.__init__(self, 'ui.xaml')
        phase_ui.aplicar_tema_md3(self)
        self.bitolas = bitolas
        self.tipos = [t for t in tipos if t != u'Outro'] + [u'Outro']
        self.acao_pendente = None
        self.estado_retorno = estado or {}

        self.TxtContexto.Text = u'Projeto ativo: {}'.format(doc.Title)
        self.CmbTipoCondutor.ItemsSource = self.tipos
        self.CmbBitola.ItemsSource = [self._rotulo_bitola(b) for b in bitolas]

        tipo_ini = self.estado_retorno.get('tipo_condutor')
        if tipo_ini is None:
            tipo_ini = self.tipos[0] if self.tipos else u''
        self._selecionar_tipo_condutor(tipo_ini)

        idx_bit = self.estado_retorno.get('bitola_idx', 0)
        if idx_bit == 0:
            for i, (_, val) in enumerate(bitolas):
                if abs(val - 2.5) < 1e-4:
                    idx_bit = i
                    break
        if 0 <= idx_bit < len(bitolas):
            self.CmbBitola.SelectedIndex = idx_bit

        self.TxtVias.Text = to_text(self.estado_retorno.get('vias') or u'3')
        self.ChkRedeConectada.IsChecked = bool(self.estado_retorno.get('usar_rede', True))

        self.eletrodutos_inspecionados = list(self.estado_retorno.get('eletrodutos') or [])
        self.TxtStatusRodape.Text = to_text(self.estado_retorno.get('status_rodape') or u'')

        self._atualizar_resumo_cabo()
        self._atualizar_tabela_inspecao()

        self.BtnVia1.Click += lambda s, e: self._definir_vias(1)
        self.BtnVia2.Click += lambda s, e: self._definir_vias(2)
        self.BtnVia3.Click += lambda s, e: self._definir_vias(3)
        self.BtnVia4.Click += lambda s, e: self._definir_vias(4)
        self.BtnVia5.Click += lambda s, e: self._definir_vias(5)

        self.CmbTipoCondutor.SelectionChanged += self._tipo_condutor_mudou
        self.TxtTipoCondutorOutro.TextChanged += lambda s, e: self._atualizar_resumo_cabo()
        self.CmbBitola.SelectionChanged += lambda s, e: self._atualizar_resumo_cabo()
        self.TxtVias.TextChanged += lambda s, e: self._atualizar_resumo_cabo()

        self.LvCabosExistentes.SelectionChanged += lambda s, e: self._atualizar_botoes_limpeza()
        self.BtnInspecionar.Click += self._iniciar_inspecao
        self.BtnLancar.Click += self._iniciar_lancamento
        self.BtnLimparSelecionado.Click += self._limpar_selecionado
        self.BtnLimparTodos.Click += self._limpar_todos
        self.BtnLancarNosInspecionados.Click += self._lancar_nos_inspecionados
        self.BtnFechar.Click += lambda s, e: self.Close()
        self.PreviewKeyDown += self._tecla_atalho

    def _rotulo_bitola(self, item):
        nome_param, val = item
        if abs(val - round(val)) < 1e-6:
            num_txt = to_text(int(round(val)))
        else:
            num_txt = u'{:.1f}'.format(val).replace(u'.', u',')
        return u'{} mm²  ({})'.format(num_txt, nome_param)

    def _definir_vias(self, n):
        self.TxtVias.Text = to_text(n)

    def _tecla_atalho(self, sender, e):
        if e.Key == Key.Escape:
            e.Handled = True
            self.Close()

    def _selecionar_tipo_condutor(self, valor):
        val = to_text(valor).strip()
        if val in self.tipos and val != u'Outro':
            self.CmbTipoCondutor.SelectedItem = val
            self.TxtTipoCondutorOutro.Visibility = Visibility.Collapsed
            self.TxtTipoCondutorOutro.Text = u''
        else:
            self.CmbTipoCondutor.SelectedItem = u'Outro'
            self.TxtTipoCondutorOutro.Visibility = Visibility.Visible
            self.TxtTipoCondutorOutro.Text = u'' if val == u'Outro' else val

    def _tipo_condutor_mudou(self, sender, e):
        sel = to_text(self.CmbTipoCondutor.SelectedItem).strip()
        if sel == u'Outro':
            self.TxtTipoCondutorOutro.Visibility = Visibility.Visible
            self.TxtTipoCondutorOutro.Focus()
        else:
            self.TxtTipoCondutorOutro.Visibility = Visibility.Collapsed
        self._atualizar_resumo_cabo()

    def _tipo_condutor_atual(self):
        sel = to_text(self.CmbTipoCondutor.SelectedItem).strip()
        if sel == u'Outro':
            return to_text(self.TxtTipoCondutorOutro.Text).strip()
        return sel

    def _cabo_configurado(self):
        idx = self.CmbBitola.SelectedIndex
        if idx < 0 or idx >= len(self.bitolas):
            return None, u'Selecione uma bitola.'
        nome_param, secao_val = self.bitolas[idx]
        vias_num = valor_numero(self.TxtVias.Text)
        if vias_num is None or vias_num <= 0 or abs(vias_num - round(vias_num)) > 1e-6:
            return None, u'Informe uma quantidade de vias inteira positiva (ex.: 2, 3).'
        vias = int(round(vias_num))
        tipo_txt = self._tipo_condutor_atual()
        if to_text(self.CmbTipoCondutor.SelectedItem).strip() == u'Outro' and not tipo_txt:
            return None, u'Digite o tipo de condutor no campo "Outro".'
        return {
            'nome_param': nome_param,
            'secao': secao_val,
            'vias': vias,
            'tipo': tipo_txt,
        }, None

    def _atualizar_resumo_cabo(self):
        cfg, err = self._cabo_configurado()
        if err:
            self.TxtResumoCabo.Text = err
            return
        sec_txt = u'{:.1f}'.format(cfg['secao']).replace(u'.', u',')
        self.TxtResumoCabo.Text = u'Pronto: {}x {} mm² ({})'.format(
            cfg['vias'], sec_txt, cfg['tipo'] or u'sem tipo')
        if getattr(self, 'eletrodutos_inspecionados', None):
            self._atualizar_tabela_inspecao()

    def _atualizar_tabela_inspecao(self):
        els = self.eletrodutos_inspecionados
        if not els:
            self.LvCabosExistentes.ItemsSource = []
            self.TxtInspecaoResumo.Text = (
                u'Nenhum eletroduto inspecionado ainda. Clique em "Selecionar e Inspecionar" '
                u'ou "Selecionar Eletrodutos e Lançar".')
            self.BtnLancarNosInspecionados.IsEnabled = False
            self._atualizar_botoes_limpeza()
            return

        linhas = inspecionar_cabos_eletrodutos(els)
        self.LvCabosExistentes.ItemsSource = linhas

        diams = sorted(set(round(_diametro_interno_eletroduto_mm(el) or 0, 1) for el in els if _diametro_interno_eletroduto_mm(el)))
        diam_txt = u', '.join(u'Ø {:.1f} mm'.format(d).replace(u'.', u',') for d in diams) if diams else u'Ø —'

        # Resumo de ocupação atual (ou projetada com o cabo configurado se vazio)
        nbr_txt = u''
        cfg, err = self._cabo_configurado()
        if not err and cfg is not None:
            inconformes = verificar_nbr5410_eletrodutos(els, cfg, limpar_existentes=False)
            if inconformes:
                inc = inconformes[0]
                nbr_txt = (u'  |  NBR 5410 (com novo cabo): {:.1f}% > {:.0f}% → Sugestão: {}'
                           .format(inc['ocup_pct'], inc['limite_pct'], inc['sugestao']).replace(u'.', u','))
            else:
                nbr_txt = u'  |  NBR 5410 (com novo cabo): OK'

        if linhas:
            self.TxtInspecaoResumo.Text = (
                u'{} eletroduto(s) ({}) — {} registro(s) de cabos encontrados{}'
                .format(len(els), diam_txt, len(linhas), nbr_txt))
        else:
            self.TxtInspecaoResumo.Text = (
                u'{} eletroduto(s) ({}) — nenhum cabo lançado no momento{}'
                .format(len(els), diam_txt, nbr_txt))
        self.BtnLancarNosInspecionados.IsEnabled = True
        self._atualizar_botoes_limpeza()

    def _atualizar_botoes_limpeza(self):
        itens = list(self.LvCabosExistentes.ItemsSource or [])
        tem_itens = len(itens) > 0
        self.BtnLimparTodos.IsEnabled = tem_itens and bool(self.eletrodutos_inspecionados)
        sel = self.LvCabosExistentes.SelectedItem
        pode_limpar_sel = (
            sel is not None
            and bool(self.eletrodutos_inspecionados)
            and to_text(getattr(sel, 'Parametro', u'')).startswith(u'(') is False
        )
        self.BtnLimparSelecionado.IsEnabled = pode_limpar_sel

    def _salvar_estado(self):
        return {
            'tipo_condutor': self._tipo_condutor_atual(),
            'bitola_idx': self.CmbBitola.SelectedIndex,
            'vias': to_text(self.TxtVias.Text).strip(),
            'usar_rede': bool(self.ChkRedeConectada.IsChecked),
            'eletrodutos': list(self.eletrodutos_inspecionados),
            'status_rodape': to_text(self.TxtStatusRodape.Text),
        }

    def _iniciar_inspecao(self, sender, e):
        self.acao_pendente = 'inspecionar'
        self.estado_retorno = self._salvar_estado()
        self.Close()

    def _iniciar_lancamento(self, sender, e):
        _, err = self._cabo_configurado()
        if err:
            forms.alert(err, title=NOME_FERRAMENTA)
            return
        self.acao_pendente = 'lancar'
        self.estado_retorno = self._salvar_estado()
        self.Close()

    def _limpar_selecionado(self, sender, e):
        sel = self.LvCabosExistentes.SelectedItem
        if sel is None or not self.eletrodutos_inspecionados:
            return
        nome_param = sel.Parametro
        if not forms.alert(
                u'Zerar "{}" em {} eletroduto(s) inspecionado(s)?'.format(
                    nome_param, len(self.eletrodutos_inspecionados)),
                title=u'Confirmar limpeza', yes=True, no=True):
            return
        zerados = limpar_cabos_eletrodutos(self.eletrodutos_inspecionados, nome_param=nome_param)
        self.TxtStatusRodape.Text = u'Limpeza: {} campo(s) de "{}" zerado(s).'.format(zerados, nome_param)
        self._atualizar_tabela_inspecao()

    def _limpar_todos(self, sender, e):
        if not self.eletrodutos_inspecionados:
            return
        if not forms.alert(
                u'Limpar TODOS os cabos (*mm²_Fase A e Tipo de Condutor) de {} eletroduto(s)?'.format(
                    len(self.eletrodutos_inspecionados)),
                title=u'Confirmar limpeza total', yes=True, no=True):
            return
        zerados = limpar_cabos_eletrodutos(self.eletrodutos_inspecionados, nome_param=None)
        self.TxtStatusRodape.Text = u'Limpeza total: {} campo(s) zerado(s).'.format(zerados)
        self._atualizar_tabela_inspecao()

    def _lancar_nos_inspecionados(self, sender, e):
        if not self.eletrodutos_inspecionados:
            return
        cfg, err = self._cabo_configurado()
        if err:
            forms.alert(err, title=NOME_FERRAMENTA)
            return
        status = _executar_lancamento_com_confirmacao(self.eletrodutos_inspecionados, cfg)
        if status:
            self.TxtStatusRodape.Text = status
            self._atualizar_tabela_inspecao()


def _diametro_externo_cabo_mm(secao_mm2, tipo_txt=u''):
    """Estima o diâmetro externo do cabo (mm) pela bitola nominal e tipo."""
    sec = float(secao_mm2)
    d_base = DIAM_EXT_UNIPOLAR_MM[-1][1]
    if sec <= DIAM_EXT_UNIPOLAR_MM[0][0]:
        d_base = DIAM_EXT_UNIPOLAR_MM[0][1]
    else:
        for i in range(len(DIAM_EXT_UNIPOLAR_MM) - 1):
            s0, d0 = DIAM_EXT_UNIPOLAR_MM[i]
            s1, d1 = DIAM_EXT_UNIPOLAR_MM[i + 1]
            if s0 <= sec <= s1:
                t = (sec - s0) / (s1 - s0)
                d_base = d0 + t * (d1 - d0)
                break
    up = to_text(tipo_txt).upper()
    if u'PP' in up or u'MULTIPOLAR' in up or u'CONDUTORES' in up:
        if u'4 CONDUTORES' in up:
            d_base *= 2.2
        elif u'3 CONDUTORES' in up:
            d_base *= 2.0
        else:
            d_base *= 1.85
    return d_base


def _taxa_max_nbr5410(total_condutores):
    """NBR 5410 (6.2.11.1.6): 1 cond. = 53%, 2 cond. = 31%, 3 ou mais = 40%."""
    if total_condutores <= 1:
        return 0.53
    if total_condutores == 2:
        return 0.31
    return 0.40


def _diametro_interno_eletroduto_mm(el):
    for bip in (DB.BuiltInParameter.RBS_CONDUIT_INNER_DIAM_PARAM,
                DB.BuiltInParameter.RBS_CONDUIT_DIAMETER_PARAM):
        p = el.get_Parameter(bip)
        if p is not None and p.HasValue:
            val_mm = p.AsDouble() * 304.8
            if val_mm > 0:
                return val_mm
    return None


def _sugerir_duto_nbr5410(area_cabos_mm2, taxa_max):
    for rotulo, d_int in DUTOS_COMERCIAIS_MM:
        area_duto = math.pi * (d_int * 0.5) ** 2
        ocup = area_cabos_mm2 / area_duto
        if ocup <= taxa_max:
            return rotulo, ocup * 100.0
    return u'> 110 mm (4")', None


def verificar_nbr5410_eletrodutos(eletrodutos, cfg, limpar_existentes=False):
    """Retorna lista de inconformidades NBR 5410: [{'el', 'd_atual_mm', 'ocup_pct', 'limite_pct', 'sugestao', 'sug_pct'}]."""
    inconformes = []
    nome_novo = to_text(cfg['nome_param']).strip()
    d_novo = _diametro_externo_cabo_mm(cfg['secao'], cfg.get('tipo', u''))
    area_novo = math.pi * (d_novo * 0.5) ** 2

    for el in eletrodutos:
        d_int = _diametro_interno_eletroduto_mm(el)
        if d_int is None or d_int <= 0:
            continue
        area_interna = math.pi * (d_int * 0.5) ** 2

        total_cond = int(cfg['vias'])
        area_total = total_cond * area_novo

        if not limpar_existentes:
            p_tipo = _localizar_param(el, [PARAM_TIPO_CONDUTOR])
            tipo_exist = to_text(p_tipo.AsString()).strip() if p_tipo and p_tipo.HasValue else u''
            for p in el.Parameters:
                try:
                    n = to_text(p.Definition.Name).strip()
                    if not _eh_param_bitola_fase_a(n) or n == nome_novo:
                        continue
                    v = _ler_qtd_parametro(p)
                    if v is not None and v > 0:
                        sec_exist = _extrair_numero_bitola(n)
                        d_ex = _diametro_externo_cabo_mm(sec_exist, tipo_exist)
                        total_cond += int(round(v))
                        area_total += v * (math.pi * (d_ex * 0.5) ** 2)
                except Exception:
                    continue

        limite = _taxa_max_nbr5410(total_cond)
        ocup = area_total / area_interna
        if ocup > limite:
            sug_nome, sug_pct = _sugerir_duto_nbr5410(area_total, limite)
            inconformes.append({
                'el': el,
                'd_atual_mm': d_int,
                'ocup_pct': ocup * 100.0,
                'limite_pct': limite * 100.0,
                'sugestao': sug_nome,
                'sug_pct': sug_pct,
            })
    return inconformes


def _executar_lancamento_com_confirmacao(eletrodutos, cfg):
    linhas_exist = inspecionar_cabos_eletrodutos(eletrodutos)
    limpar_existentes = False
    if linhas_exist:
        resumo = [u'• {} ({} via(s)) — {} — {}'.format(
            l.Parametro, l.Vias, l.TipoCondutor, l.QtdEletrodutos) for l in linhas_exist[:8]]
        if len(linhas_exist) > 8:
            resumo.append(u'• ... e mais {} registro(s)'.format(len(linhas_exist) - 8))
        msg = (
            u'Foram encontrados cabos já lançados nos {} eletroduto(s):\n\n'
            u'{}\n\n'
            u'Deseja limpar os cabos existentes antes de lançar o novo?\n\n'
            u'• Sim: limpa as outras bitolas e grava a nova.\n'
            u'• Não: mantém as outras bitolas e grava também a nova.\n'
            u'• Cancelar: não altera nada.'
        ).format(len(eletrodutos), u'\n'.join(resumo))
        resp = forms.alert(msg, title=u'Cabos já existentes', yes=True, no=True, cancel=True)
        if resp is None:
            return None
        limpar_existentes = bool(resp)

    inconformes = verificar_nbr5410_eletrodutos(eletrodutos, cfg, limpar_existentes=limpar_existentes)
    if inconformes:
        amostras = []
        for inc in inconformes[:5]:
            sug_extra = (u' ({:.1f}%)'.format(inc['sug_pct']).replace(u'.', u',')
                         if inc['sug_pct'] is not None else u'')
            amostras.append(
                u'• Duto Ø{:.1f} mm: ocupação {:.1f}% > limite {:.0f}% → Sugestão: {}{}'
                .format(inc['d_atual_mm'], inc['ocup_pct'], inc['limite_pct'],
                        inc['sugestao'], sug_extra).replace(u'.', u','))
        if len(inconformes) > 5:
            amostras.append(u'• ... e mais {} eletroduto(s)'.format(len(inconformes) - 5))
        msg_nbr = (
            u'Atenção — Taxa de ocupação acima da NBR 5410 em {} de {} eletroduto(s):\n\n'
            u'{}\n\n'
            u'Deseja lançar o cabo mesmo assim?'
        ).format(len(inconformes), len(eletrodutos), u'\n'.join(amostras))
        if not forms.alert(msg_nbr, title=u'Verificação NBR 5410', yes=True, no=True):
            return u'Lançamento cancelado para ajuste do diâmetro do eletroduto.'

    atualizados, zerados, problemas = gravar_cabo_eletrodutos(
        eletrodutos,
        cfg['nome_param'],
        cfg['secao'],
        cfg['vias'],
        cfg['tipo'],
        limpar_existentes=limpar_existentes,
    )
    if problemas and atualizados == 0:
        forms.alert(u'\n'.join(problemas[:10]), title=NOME_FERRAMENTA)
        return u'Nenhum eletroduto atualizado.'
    extra = u' | {} bitola(s) anterior(es) zerada(s)'.format(zerados) if zerados else u''
    return u'Lançado {}x {} ({}) em {}/{} eletroduto(s){}.'.format(
        cfg['vias'], cfg['nome_param'], cfg['tipo'] or u'sem tipo',
        atualizados, len(eletrodutos), extra)


def _selecionar_ids_no_revit(eletrodutos):
    try:
        col = List[DB.ElementId]()
        for el in eletrodutos:
            col.Add(el.Id)
        uidoc.Selection.SetElementIds(col)
    except Exception:
        pass


def main():
    bitolas, tipos = descobrir_catalogo_projeto()
    estado = {}

    while True:
        win = JanelaLancarCabo(bitolas, tipos, estado)
        win.ShowDialog()
        acao = win.acao_pendente
        estado = win.estado_retorno
        if not acao:
            break

        usar_rede = bool(estado.get('usar_rede', True))
        try:
            if acao == 'inspecionar':
                els = selecionar_eletrodutos_revit(
                    usar_rede,
                    u'Selecione 1 ou mais eletrodutos para inspecionar e clique em Concluir (ESC cancela)')
                if els:
                    _selecionar_ids_no_revit(els)
                    estado['eletrodutos'] = els
                    estado['status_rodape'] = u'Inspeção: {} eletroduto(s) carregado(s).'.format(len(els))
                else:
                    estado['status_rodape'] = u'Seleção cancelada.'
            elif acao == 'lancar':
                idx = estado.get('bitola_idx', 0)
                nome_param, secao_val = bitolas[idx]
                cfg = {
                    'nome_param': nome_param,
                    'secao': secao_val,
                    'vias': int(round(valor_numero(estado.get('vias')))),
                    'tipo': to_text(estado.get('tipo_condutor')).strip(),
                }
                els = selecionar_eletrodutos_revit(
                    usar_rede,
                    u'Selecione 1 ou mais eletrodutos para lançar o cabo e clique em Concluir (ESC cancela)')
                if els:
                    _selecionar_ids_no_revit(els)
                    estado['eletrodutos'] = els
                    status = _executar_lancamento_com_confirmacao(els, cfg)
                    if status:
                        estado['status_rodape'] = status
                else:
                    estado['status_rodape'] = u'Seleção cancelada.'
        except Exception as ex:
            forms.alert(u'Erro na operação:\n{}'.format(erro_amigavel(ex)), title=NOME_FERRAMENTA)


if __name__ == '__main__':
    main()
