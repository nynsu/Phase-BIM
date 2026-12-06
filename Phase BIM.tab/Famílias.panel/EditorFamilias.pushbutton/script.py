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
"""Editor de Famílias - lista todas as famílias lançadas no projeto, permite pesquisar
por categoria/nome e editar parâmetros de Tipo e Instância em lote."""

import codecs
import csv

import clr
clr.AddReference('System')
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

from Microsoft.Win32 import SaveFileDialog
from System.Collections.Generic import List
from System.ComponentModel import INotifyPropertyChanged, PropertyChangedEventArgs
from System.Windows.Input import Key
from pyrevit import revit, DB, forms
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

doc = revit.doc
uidoc = revit.uidoc

try:
    text_type = unicode  # noqa: F821
except NameError:
    text_type = str

NOME_FERRAMENTA = u'Editor de Famílias'
VALOR_VARIADO = u'<valores variados>'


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


def erro_amigavel(ex):
    return to_text(ex) or u'Erro inesperado.'


def _eh_sim_nao(p):
    try:
        return p.Definition.GetDataType() == DB.SpecTypeId.Boolean.YesNo
    except Exception:
        return False


def _tipo_dado_rotulo(p):
    if p.StorageType == DB.StorageType.String:
        return u'Texto'
    if p.StorageType == DB.StorageType.Integer:
        return u'Sim/Não' if _eh_sim_nao(p) else u'Inteiro'
    if p.StorageType == DB.StorageType.Double:
        return u'Número'
    if p.StorageType == DB.StorageType.ElementId:
        return u'Elemento'
    return u'Outro'


def _ler_valor_param(p):
    if p is None or not p.HasValue:
        return u''
    try:
        if p.StorageType == DB.StorageType.String:
            return to_text(p.AsString())
        if p.StorageType == DB.StorageType.Integer:
            if _eh_sim_nao(p):
                return u'Sim' if p.AsInteger() == 1 else u'Não'
            return to_text(p.AsInteger())
        if p.StorageType == DB.StorageType.Double:
            vs = p.AsValueString()
            if vs is not None and to_text(vs).strip():
                return to_text(vs).strip()
            return u'{:.4f}'.format(p.AsDouble()).rstrip(u'0').rstrip(u'.').replace(u'.', u',')
        if p.StorageType == DB.StorageType.ElementId:
            vs = p.AsValueString()
            return to_text(vs) if vs else to_text(eid_value(p.AsElementId()))
    except Exception:
        return u''
    return u''


def _gravar_valor_param(p, texto):
    if p is None or p.IsReadOnly:
        raise Exception(u'Parâmetro somente leitura.')
    t = to_text(texto).strip()
    if p.StorageType == DB.StorageType.String:
        if not p.Set(to_text(texto)):
            raise Exception(u'O Revit não aceitou o texto.')
        return
    if p.StorageType == DB.StorageType.Integer:
        if _eh_sim_nao(p):
            low = t.lower()
            if not low or low in (u'não', u'nao', u'n', u'0', u'false', u'no'):
                val = 0
            elif low in (u'sim', u's', u'1', u'true', u'yes', u'y'):
                val = 1
            else:
                raise Exception(u'Use Sim/Não ou 1/0.')
        else:
            if not t:
                val = 0
            else:
                try:
                    val = int(round(float(t.replace(u',', u'.'))))
                except Exception:
                    raise Exception(u'Digite um número inteiro válido.')
        if not p.Set(val):
            raise Exception(u'O Revit não aceitou o valor inteiro.')
        return
    if p.StorageType == DB.StorageType.Double:
        if not t:
            if not p.Set(0.0):
                raise Exception(u'O Revit não aceitou zerar o valor.')
            return
        try:
            if p.SetValueString(t):
                return
        except Exception:
            pass
        try:
            num = float(t.replace(u',', u'.'))
        except Exception:
            raise Exception(u'Valor numérico inválido: "{}"'.format(t))
        if not p.Set(num):
            raise Exception(u'O Revit não aceitou o valor "{}".'.format(t))
        return
    raise Exception(u'Tipo de dado não editável diretamente.')


class ItemTipoFamilia(object):
    def __init__(self, categoria, nome_familia, nome_tipo, tipo_el, instancias):
        self.Categoria = categoria
        self.NomeFamilia = nome_familia
        self.NomeTipo = nome_tipo
        self.TipoElemento = tipo_el
        self.Instancias = instancias
        self.Subtitulo = u'{}  |  {}  ({}x)'.format(nome_tipo, categoria, len(instancias))


class LinhaParametro(INotifyPropertyChanged):
    def __init__(self, nome, escopo, tipo_dado, valor, editavel, on_change=None):
        self.Nome = nome
        self.Escopo = escopo
        self.TipoDado = tipo_dado
        self.Original = valor
        self._valor = valor
        self.Editavel = editavel
        self._on_change = on_change
        self._handlers = []

    def add_PropertyChanged(self, handler):
        self._handlers.append(handler)

    def remove_PropertyChanged(self, handler):
        if handler in self._handlers:
            self._handlers.remove(handler)

    def _notify(self, prop):
        args = PropertyChangedEventArgs(prop)
        for h in list(self._handlers):
            try:
                h(self, args)
            except Exception:
                pass

    @property
    def Valor(self):
        return self._valor

    @Valor.setter
    def Valor(self, novo):
        novo_txt = to_text(novo)
        if not self.Editavel:
            return
        if novo_txt != self._valor:
            self._valor = novo_txt
            self._notify('Valor')
            self._notify('Status')
            if self._on_change is not None:
                self._on_change()

    @property
    def Alterado(self):
        return self.Editavel and self._valor != self.Original

    @property
    def Status(self):
        if not self.Editavel:
            return u'Somente leitura'
        if self.Alterado:
            return u'Alterado *'
        return u'Editável'


def coletar_tabelas_projeto():
    """Retorna [(nome_tabela, ViewSchedule, em_prancha)] das tabelas de quantidades do projeto."""
    em_prancha_ids = set()
    for ssi in DB.FilteredElementCollector(doc).OfClass(DB.ScheduleSheetInstance):
        try:
            em_prancha_ids.add(eid_value(ssi.ScheduleId))
        except Exception:
            continue

    tabelas = []
    for vs in DB.FilteredElementCollector(doc).OfClass(DB.ViewSchedule):
        try:
            if vs.IsTemplate:
                continue
            if getattr(vs, 'IsTitleblockRevisionSchedule', False):
                continue
            if getattr(vs, 'IsInternalKeynoteSchedule', False):
                continue
            nome = to_text(vs.Name).strip()
            if nome:
                tabelas.append((nome, vs, eid_value(vs.Id) in em_prancha_ids))
        except Exception:
            continue
    tabelas.sort(key=lambda x: x[0].lower())
    return tabelas


def coletar_familias_lancadas(schedule=None):
    """Agrupa todas as FamilyInstance lançadas no projeto (ou filtradas por uma tabela) por (Categoria, Família, Tipo)."""
    grupos = {}
    if schedule is not None:
        collector = DB.FilteredElementCollector(doc, schedule.Id)
    else:
        collector = DB.FilteredElementCollector(doc)
    instancias = collector.OfClass(DB.FamilyInstance).WhereElementIsNotElementType()

    for inst in instancias:
        try:
            cat = inst.Category
            if cat is None:
                continue
            cat_nome = to_text(cat.Name).strip()
            tipo_id = inst.GetTypeId()
            tipo_el = doc.GetElement(tipo_id) if tipo_id is not None else None
            if tipo_el is None:
                continue
            fam_nome = to_text(getattr(tipo_el, 'FamilyName', u'')).strip() or u'(Sem família)'
            p_nome = tipo_el.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
            tipo_nome = to_text(p_nome.AsString()).strip() if p_nome and p_nome.HasValue else to_text(tipo_el.Name).strip()
            chave = (cat_nome, fam_nome, tipo_nome, eid_value(tipo_id))
            if chave not in grupos:
                grupos[chave] = [tipo_el, []]
            grupos[chave][1].append(inst)
        except Exception:
            continue

    itens = []
    for (cat_nome, fam_nome, tipo_nome, _), (tipo_el, insts) in grupos.items():
        itens.append(ItemTipoFamilia(cat_nome, fam_nome, tipo_nome, tipo_el, insts))
    itens.sort(key=lambda x: (x.NomeFamilia.lower(), x.NomeTipo.lower(), x.Categoria.lower()))
    return itens


class _FamilyLoadOptions(DB.IFamilyLoadOptions):
    def OnFamilyFound(self, familyInUse, overwriteParameterValues):
        overwriteParameterValues.Value = False
        return True

    def OnSharedFamilyFound(self, sharedFamily, familyInUse, source, overwriteParameterValues):
        source.Value = DB.FamilySource.Family
        overwriteParameterValues.Value = False
        return True


def remover_formula_familia(tipo_el, nome_param):
    """Abre a família (.rfa) em background via EditFamily, remove a fórmula do parâmetro e recarrega no projeto."""
    fam = getattr(tipo_el, 'Family', None)
    if fam is None or not getattr(fam, 'IsEditable', False):
        raise Exception(u'Esta família não é editável (.rfa).')

    fam_doc = doc.EditFamily(fam)
    if fam_doc is None:
        raise Exception(u'Não foi possível abrir a família para edição.')
    try:
        fm = fam_doc.FamilyManager
        fp = None
        for p_fam in fm.Parameters:
            try:
                if to_text(p_fam.Definition.Name).strip() == nome_param:
                    fp = p_fam
                    break
            except Exception:
                continue
        if fp is None:
            raise Exception(u'Parâmetro "{}" não encontrado dentro do arquivo da família.'.format(nome_param))
        formula_atual = to_text(getattr(fp, 'Formula', u'')).strip()
        if not formula_atual:
            raise Exception(u'O parâmetro "{}" não possui fórmula no .rfa (é somente leitura nativo do Revit).'.format(nome_param))

        t_fam = DB.Transaction(fam_doc, u'Remover fórmula - {}'.format(nome_param))
        t_fam.Start()
        try:
            fm.SetFormula(fp, None)
            if t_fam.Commit() != DB.TransactionStatus.Committed:
                raise Exception(u'O Revit não confirmou a remoção da fórmula no .rfa.')
        except Exception:
            if t_fam.HasStarted() and not t_fam.HasEnded():
                t_fam.RollBack()
            raise

        fam_doc.LoadFamily(doc, _FamilyLoadOptions())
        return formula_atual
    finally:
        try:
            fam_doc.Close(False)
        except Exception:
            pass


def _parametros_elemento_mapa(el):
    """Retorna dict {nome_param: Parameter} evitando duplicatas."""
    mapa = {}
    if el is None:
        return mapa
    for p in el.Parameters:
        try:
            nome = to_text(p.Definition.Name).strip()
            if not nome:
                continue
            if nome not in mapa or (mapa[nome].IsReadOnly and not p.IsReadOnly):
                mapa[nome] = p
        except Exception:
            continue
    return mapa


def montar_linhas_parametros_lote(itens_selecionados, on_change=None):
    """Monta parâmetros em comum (Tipo e Instância) para múltiplos tipos selecionados."""
    if not itens_selecionados:
        return []
    if len(itens_selecionados) == 1:
        return montar_linhas_parametros(itens_selecionados[0], inst_alvo=None, on_change=on_change)

    linhas = []

    # 1) Parâmetros de Tipo em comum entre todos os tipos selecionados
    mapas_tipo = [_parametros_elemento_mapa(it.TipoElemento) for it in itens_selecionados]
    nomes_comuns_tipo = set(mapas_tipo[0].keys())
    for mp in mapas_tipo[1:]:
        nomes_comuns_tipo &= set(mp.keys())

    for nome in sorted(nomes_comuns_tipo, key=lambda s: s.lower()):
        p0 = mapas_tipo[0][nome]
        editavel = all(
            (not mp[nome].IsReadOnly) and (mp[nome].StorageType != DB.StorageType.ElementId)
            for mp in mapas_tipo)
        valores = set(_ler_valor_param(mp[nome]) for mp in mapas_tipo)
        val = list(valores)[0] if len(valores) == 1 else VALOR_VARIADO
        linhas.append(LinhaParametro(
            nome, u'Tipo', _tipo_dado_rotulo(p0), val, editavel, on_change))

    # 2) Parâmetros de Instância em comum entre todas as instâncias de todos os tipos
    todas_inst = []
    for it in itens_selecionados:
        todas_inst.extend(it.Instancias)
    if todas_inst:
        mapas_inst = [_parametros_elemento_mapa(inst) for inst in todas_inst]
        nomes_comuns_inst = set(mapas_inst[0].keys())
        for mp in mapas_inst[1:]:
            nomes_comuns_inst &= set(mp.keys())

        for nome in sorted(nomes_comuns_inst, key=lambda s: s.lower()):
            p0 = mapas_inst[0][nome]
            editavel = all(
                (not mp[nome].IsReadOnly) and (mp[nome].StorageType != DB.StorageType.ElementId)
                for mp in mapas_inst)
            valores = set()
            for mp in mapas_inst:
                valores.add(_ler_valor_param(mp[nome]))
                if len(valores) > 1:
                    break
            val = list(valores)[0] if len(valores) == 1 else VALOR_VARIADO
            linhas.append(LinhaParametro(
                nome, u'Instância', _tipo_dado_rotulo(p0), val, editavel, on_change))

    return linhas


def montar_linhas_parametros(item_tipo, inst_alvo=None, on_change=None):
    """Monta linhas de parâmetros de Tipo + Instância para o item selecionado."""
    linhas = []

    # 1) Parâmetros de Tipo
    mapa_tipo = _parametros_elemento_mapa(item_tipo.TipoElemento)
    for nome in sorted(mapa_tipo.keys(), key=lambda s: s.lower()):
        p = mapa_tipo[nome]
        editavel = (not p.IsReadOnly) and (p.StorageType != DB.StorageType.ElementId)
        linhas.append(LinhaParametro(
            nome, u'Tipo', _tipo_dado_rotulo(p), _ler_valor_param(p), editavel, on_change))

    # 2) Parâmetros de Instância (única ou lote)
    alvo_lista = [inst_alvo] if inst_alvo is not None else item_tipo.Instancias
    if alvo_lista:
        mapa_ref = _parametros_elemento_mapa(alvo_lista[0])
        for nome in sorted(mapa_ref.keys(), key=lambda s: s.lower()):
            p0 = mapa_ref[nome]
            editavel = (not p0.IsReadOnly) and (p0.StorageType != DB.StorageType.ElementId)
            if len(alvo_lista) == 1:
                val = _ler_valor_param(p0)
            else:
                valores = set()
                for inst in alvo_lista:
                    pi = inst.LookupParameter(nome)
                    valores.add(_ler_valor_param(pi))
                    if len(valores) > 1:
                        break
                val = list(valores)[0] if len(valores) == 1 else VALOR_VARIADO
            linhas.append(LinhaParametro(
                nome, u'Instância', _tipo_dado_rotulo(p0), val, editavel, on_change))

    return linhas


class JanelaEditorFamilias(forms.WPFWindow):
    def __init__(self, itens, tabelas):
        forms.WPFWindow.__init__(self, 'ui.xaml')
        phase_ui.aplicar_tema_md3(self)
        self.todos_itens = itens
        self.todas_tabelas = tabelas
        self.tabelas = list(tabelas)
        self.itens_filtrados = []
        self.item_atual = None
        self.itens_selecionados = []
        self.linhas_todas = []
        self.trocando = False

        self.TxtContexto.Text = u'Projeto ativo: {}'.format(doc.Title)
        self._atualizar_resumo_projeto()

        self._atualizar_lista_tabelas()
        self._atualizar_categorias()

        self.ChkSoTabelasEmPrancha.Checked += lambda s, e: self._atualizar_lista_tabelas()
        self.ChkSoTabelasEmPrancha.Unchecked += lambda s, e: self._atualizar_lista_tabelas()
        self.CmbTabela.SelectionChanged += self._tabela_mudou
        self.CmbCategoria.SelectionChanged += lambda s, e: self._filtrar_tipos()
        self.TxtBuscaFamilia.TextChanged += lambda s, e: self._filtrar_tipos()
        self.BtnLimparBuscaFam.Click += lambda s, e: setattr(self.TxtBuscaFamilia, 'Text', u'')
        self.LbTipos.SelectionChanged += self._tipo_mudou
        self.CmbInstancia.SelectionChanged += self._instancia_mudou

        self.TxtBuscaParam.TextChanged += lambda s, e: self._aplicar_filtro_params()
        self.CmbFiltroEscopo.SelectionChanged += lambda s, e: self._aplicar_filtro_params()
        self.ChkSoEditaveis.Checked += lambda s, e: self._aplicar_filtro_params()
        self.ChkSoEditaveis.Unchecked += lambda s, e: self._aplicar_filtro_params()
        self.ChkSoVazios.Checked += lambda s, e: self._aplicar_filtro_params()
        self.ChkSoVazios.Unchecked += lambda s, e: self._aplicar_filtro_params()

        self.DgParametros.BeginningEdit += self._antes_editar_celula
        self.DgParametros.SelectionChanged += lambda s, e: self._atualizar_btn_limpar()
        self.BtnLimparValor.Click += self._limpar_valor_selecionado
        self.BtnRemoverFormula.Click += self._remover_formula_selecionada
        self.BtnSelecionarRevit.Click += self._selecionar_no_revit
        self.BtnZoomRevit.Click += self._zoom_no_revit
        self.BtnExportarCsv.Click += self._exportar_csv
        self.BtnDescartar.Click += self._descartar_alteracoes
        self.BtnGravar.Click += self._gravar_alteracoes
        self.BtnFechar.Click += lambda s, e: self.Close()
        self.PreviewKeyDown += self._tecla_atalho

        self._filtrar_tipos()

    def _tecla_atalho(self, sender, e):
        if e.Key == Key.Escape:
            e.Handled = True
            self.Close()

    def _alteracoes_pendentes(self):
        return [l for l in self.linhas_todas if l.Alterado]

    def _atualizar_botoes_acao(self):
        alt = self._alteracoes_pendentes()
        n = len(alt)
        self.BtnGravar.IsEnabled = n > 0
        self.BtnDescartar.IsEnabled = n > 0
        self.BtnGravar.Content = (
            u'Gravar Alterações ({})'.format(n) if n > 0 else u'Gravar Alterações')

    def _atualizar_lista_tabelas(self):
        so_prancha = bool(self.ChkSoTabelasEmPrancha.IsChecked)
        self.tabelas = [t for t in self.todas_tabelas if (not so_prancha or t[2])]
        troc_ant = self.trocando
        self.trocando = True
        try:
            self.CmbTabela.ItemsSource = [u'Todas (projeto inteiro)'] + [t[0] for t in self.tabelas]
            self.CmbTabela.SelectedIndex = 0
        finally:
            self.trocando = troc_ant
        if not troc_ant:
            self._tabela_mudou(None, None)

    def _atualizar_resumo_projeto(self):
        total_inst = sum(len(i.Instancias) for i in self.todos_itens)
        self.TxtResumoProjeto.Text = u'{} tipo(s)  |  {} instância(s)'.format(len(self.todos_itens), total_inst)

    def _atualizar_categorias(self):
        cats = sorted(set(i.Categoria for i in self.todos_itens), key=lambda s: s.lower())
        troc_ant = self.trocando
        self.trocando = True
        try:
            self.CmbCategoria.ItemsSource = [u'Todas as categorias'] + cats
            self.CmbCategoria.SelectedIndex = 0
        finally:
            self.trocando = troc_ant

    def _tabela_mudou(self, sender, e):
        if self.trocando:
            return
        if not self._confirmar_descarte_se_pendente():
            return
        idx = self.CmbTabela.SelectedIndex
        sched = self.tabelas[idx - 1][1] if (idx > 0 and (idx - 1) < len(self.tabelas)) else None
        self.todos_itens = coletar_familias_lancadas(sched)
        self._atualizar_resumo_projeto()
        self._atualizar_categorias()
        self.item_atual = None
        self._filtrar_tipos()

    def _filtrar_tipos(self):
        cat_sel = to_text(self.CmbCategoria.SelectedItem).strip()
        busca = to_text(self.TxtBuscaFamilia.Text).strip().lower()
        filtrados = []
        for item in self.todos_itens:
            if cat_sel and cat_sel != u'Todas as categorias' and item.Categoria != cat_sel:
                continue
            if busca:
                alvo = u'{} {} {}'.format(item.NomeFamilia, item.NomeTipo, item.Categoria).lower()
                if busca not in alvo:
                    continue
            filtrados.append(item)
        self.itens_filtrados = filtrados
        self.LbTipos.ItemsSource = filtrados
        self.TxtContagemTipos.Text = u'{} tipo(s) encontrado(s)'.format(len(filtrados))
        if filtrados:
            self.LbTipos.SelectedIndex = 0
        else:
            self.item_atual = None
            self.linhas_todas = []
            self._aplicar_filtro_params()

    def _confirmar_descarte_se_pendente(self):
        alt = self._alteracoes_pendentes()
        if not alt:
            return True
        return bool(forms.alert(
            u'Há {} alteração(ões) não gravada(s). Descartar e continuar?'.format(len(alt)),
            title=u'Alterações não gravadas', yes=True, no=True))

    def _tipo_mudou(self, sender, e):
        if self.trocando:
            return
        selecionados = list(self.LbTipos.SelectedItems)
        if not selecionados:
            return
        if selecionados == self.itens_selecionados:
            return
        if not self._confirmar_descarte_se_pendente():
            self.trocando = True
            try:
                self.LbTipos.SelectedItems.Clear()
                for it in self.itens_selecionados:
                    self.LbTipos.SelectedItems.Add(it)
            finally:
                self.trocando = False
            return

        self.itens_selecionados = selecionados
        self.item_atual = selecionados[0] if len(selecionados) == 1 else None
        self.trocando = True
        try:
            if len(selecionados) == 1:
                novo = selecionados[0]
                self.TxtHeaderParams.Text = u'Parâmetros — {} : {}'.format(novo.NomeFamilia, novo.NomeTipo)
                opcoes = [u'Todas as {} instância(s) (em lote)'.format(len(novo.Instancias))]
                for inst in novo.Instancias:
                    p_marca = inst.get_Parameter(DB.BuiltInParameter.ALL_MODEL_MARK)
                    m_txt = to_text(p_marca.AsString()).strip() if p_marca and p_marca.HasValue else u''
                    extra = u' [{}]'.format(m_txt) if m_txt else u''
                    opcoes.append(u'Instância #{} {}'.format(eid_value(inst.Id), extra).strip())
                self.CmbInstancia.ItemsSource = opcoes
                self.CmbInstancia.SelectedIndex = 0
                self.CmbInstancia.IsEnabled = True
            else:
                tot_inst = sum(len(it.Instancias) for it in selecionados)
                self.TxtHeaderParams.Text = u'Parâmetros em conjunto — {} tipo(s) selecionado(s)'.format(len(selecionados))
                self.CmbInstancia.ItemsSource = [
                    u'Todas as {} instância(s) dos {} tipos (em lote)'.format(tot_inst, len(selecionados))
                ]
                self.CmbInstancia.SelectedIndex = 0
                self.CmbInstancia.IsEnabled = False
        finally:
            self.trocando = False
        self._recarregar_parametros()

    def _instancia_mudou(self, sender, e):
        if self.trocando or not self.itens_selecionados:
            return
        if not self._confirmar_descarte_se_pendente():
            return
        self._recarregar_parametros()

    def _instancia_alvo_atual(self):
        if len(self.itens_selecionados) != 1 or self.item_atual is None:
            return None
        idx = self.CmbInstancia.SelectedIndex
        if idx > 0 and (idx - 1) < len(self.item_atual.Instancias):
            return self.item_atual.Instancias[idx - 1]
        return None

    def _recarregar_parametros(self):
        if not self.itens_selecionados:
            self.linhas_todas = []
        elif len(self.itens_selecionados) == 1:
            self.linhas_todas = montar_linhas_parametros(
                self.itens_selecionados[0],
                inst_alvo=self._instancia_alvo_atual(),
                on_change=self._atualizar_botoes_acao)
        else:
            self.linhas_todas = montar_linhas_parametros_lote(
                self.itens_selecionados,
                on_change=self._atualizar_botoes_acao)
        self._aplicar_filtro_params()
        self._atualizar_botoes_acao()

    def _aplicar_filtro_params(self):
        busca = to_text(self.TxtBuscaParam.Text).strip().lower()
        escopo_item = self.CmbFiltroEscopo.SelectedItem
        escopo_sel = to_text(escopo_item.Content if hasattr(escopo_item, 'Content') else escopo_item).strip()
        so_edit = bool(self.ChkSoEditaveis.IsChecked)
        so_vazios = bool(self.ChkSoVazios.IsChecked)

        visiveis = []
        for l in self.linhas_todas:
            if busca and busca not in l.Nome.lower():
                continue
            if escopo_sel == u'Só Tipo' and l.Escopo != u'Tipo':
                continue
            if escopo_sel == u'Só Instância' and l.Escopo != u'Instância':
                continue
            if so_edit and not l.Editavel:
                continue
            if so_vazios and to_text(l.Valor).strip() not in (u'', VALOR_VARIADO):
                continue
            visiveis.append(l)

        self.DgParametros.ItemsSource = visiveis
        if not self.itens_selecionados:
            self.TxtContagemParams.Text = u'Selecione uma família/tipo à esquerda para visualizar e editar os parâmetros.'
        else:
            self.TxtContagemParams.Text = u'{} parâmetro(s) exibido(s) de {} total.'.format(
                len(visiveis), len(self.linhas_todas))

    def _atualizar_btn_limpar(self):
        row = self.DgParametros.SelectedItem
        self.BtnLimparValor.IsEnabled = bool(row is not None and getattr(row, 'Editavel', False))
        self.BtnRemoverFormula.IsEnabled = bool(
            row is not None and not getattr(row, 'Editavel', True) and bool(self.itens_selecionados))

    def _remover_formula_selecionada(self, sender, e):
        row = self.DgParametros.SelectedItem
        if row is None or not self.itens_selecionados or getattr(row, 'Editavel', True):
            return
        familias_unicas = []
        fam_ids = set()
        for it in self.itens_selecionados:
            fam = getattr(it.TipoElemento, 'Family', None)
            if fam is not None and eid_value(fam.Id) not in fam_ids:
                fam_ids.add(eid_value(fam.Id))
                familias_unicas.append(it)
        if not familias_unicas:
            return
        if len(familias_unicas) == 1:
            msg = u'Remover a fórmula do parâmetro "{}" dentro da família "{}" (.rfa) e recarregar no projeto?'.format(
                row.Nome, familias_unicas[0].NomeFamilia)
        else:
            msg = u'Remover a fórmula do parâmetro "{}" em {} família(s) (.rfa) e recarregar no projeto?'.format(
                row.Nome, len(familias_unicas))
        if not forms.alert(msg, title=u'Destravar fórmula (.rfa)', yes=True, no=True):
            return
        removidas = 0
        erros = []
        for it in familias_unicas:
            try:
                remover_formula_familia(it.TipoElemento, row.Nome)
                removidas += 1
            except Exception as ex:
                erros.append(u'{}: {}'.format(it.NomeFamilia, erro_amigavel(ex)))
        self._recarregar_parametros()
        if removidas > 0:
            self.TxtStatusRodape.Text = u'Fórmula removida de "{}" em {} família(s).'.format(row.Nome, removidas)
        if erros and removidas == 0:
            forms.alert(u'\n'.join(erros[:10]), title=NOME_FERRAMENTA)
        elif erros:
            forms.alert(u'Removida em {} família(s).\n\nAvisos:\n{}'.format(removidas, u'\n'.join(erros[:8])),
                        title=NOME_FERRAMENTA)

    def _limpar_valor_selecionado(self, sender, e):
        row = self.DgParametros.SelectedItem
        if row is None or not getattr(row, 'Editavel', False):
            return
        if row.TipoDado in (u'Número', u'Inteiro'):
            row.Valor = u'0'
        elif row.TipoDado == u'Sim/Não':
            row.Valor = u'Não'
        else:
            row.Valor = u''

    def _antes_editar_celula(self, sender, e):
        row = e.Row.Item
        if row is not None and not getattr(row, 'Editavel', False):
            e.Cancel = True

    def _ids_alvo(self):
        if not self.itens_selecionados:
            return []
        if len(self.itens_selecionados) == 1:
            inst = self._instancia_alvo_atual()
            alvo = [inst] if inst is not None else self.itens_selecionados[0].Instancias
            return [el.Id for el in alvo]
        ids = []
        for it in self.itens_selecionados:
            for el in it.Instancias:
                ids.append(el.Id)
        return ids

    def _selecionar_no_revit(self, sender, e):
        ids = self._ids_alvo()
        if not ids:
            return
        col = List[DB.ElementId]()
        for eid in ids:
            col.Add(eid)
        uidoc.Selection.SetElementIds(col)
        self.TxtStatusRodape.Text = u'{} elemento(s) selecionado(s) no Revit.'.format(len(ids))

    def _zoom_no_revit(self, sender, e):
        ids = self._ids_alvo()
        if not ids:
            return
        col = List[DB.ElementId]()
        for eid in ids:
            col.Add(eid)
        try:
            uidoc.Selection.SetElementIds(col)
            uidoc.ShowElements(col)
        except Exception as ex:
            forms.alert(u'Não foi possível dar zoom:\n{}'.format(erro_amigavel(ex)), title=NOME_FERRAMENTA)

    def _descartar_alteracoes(self, sender, e):
        self._recarregar_parametros()
        self.TxtStatusRodape.Text = u'Alterações descartadas.'

    def _exportar_csv(self, sender, e):
        linhas = list(self.DgParametros.ItemsSource or [])
        if not linhas:
            forms.alert(u'Nenhum parâmetro para exportar.', title=NOME_FERRAMENTA)
            return
        dlg = SaveFileDialog()
        dlg.Filter = u'Arquivo CSV (*.csv)|*.csv'
        nome_base = (self.item_atual.NomeFamilia + u'_' + self.item_atual.NomeTipo) if self.item_atual else u'parametros'
        dlg.FileName = u'{}.csv'.format(nome_base.replace(u' ', u'_').replace(u'/', u'-'))
        if not dlg.ShowDialog():
            return
        try:
            with codecs.open(dlg.FileName, 'w', encoding='utf-8') as f:
                f.write(u'\ufeff')
                w = csv.writer(f, delimiter=';')
                w.writerow(['Parametro', 'Escopo', 'Tipo', 'Valor', 'Status'])
                for l in linhas:
                    w.writerow([
                        l.Nome.encode('utf-8'),
                        l.Escopo.encode('utf-8'),
                        l.TipoDado.encode('utf-8'),
                        l.Valor.encode('utf-8'),
                        l.Status.encode('utf-8'),
                    ])
            self.TxtStatusRodape.Text = u'CSV exportado: {}'.format(dlg.FileName)
        except Exception as ex:
            forms.alert(u'Erro ao exportar CSV:\n{}'.format(erro_amigavel(ex)), title=NOME_FERRAMENTA)

    def _gravar_alteracoes(self, sender, e):
        alt = self._alteracoes_pendentes()
        if not alt or not self.itens_selecionados:
            return

        resumo = [u'• [{}] {}: "{}" → "{}"'.format(l.Escopo, l.Nome, l.Original, l.Valor) for l in alt[:12]]
        if len(alt) > 12:
            resumo.append(u'• ... e mais {} alteração(ões)'.format(len(alt) - 12))
        if len(self.itens_selecionados) == 1:
            alvo_desc = u'{} : {}'.format(self.itens_selecionados[0].NomeFamilia, self.itens_selecionados[0].NomeTipo)
        else:
            alvo_desc = u'{} tipos selecionados em conjunto'.format(len(self.itens_selecionados))
        if not forms.alert(
                u'Gravar {} alteração(ões) em "{}"?\n\n{}'.format(
                    len(alt), alvo_desc, u'\n'.join(resumo)),
                title=u'Confirmar gravação', yes=True, no=True):
            return

        inst_alvo = self._instancia_alvo_atual()
        if len(self.itens_selecionados) == 1 and inst_alvo is not None:
            instancias = [inst_alvo]
        else:
            instancias = []
            for it in self.itens_selecionados:
                instancias.extend(it.Instancias)

        t = DB.Transaction(doc, NOME_FERRAMENTA)
        t.Start()
        erros = []
        gravados = 0
        try:
            for l in alt:
                if l.Escopo == u'Tipo':
                    ok_tipo = 0
                    for it in self.itens_selecionados:
                        p = it.TipoElemento.LookupParameter(l.Nome)
                        if p is None:
                            continue
                        try:
                            _gravar_valor_param(p, l.Valor)
                            ok_tipo += 1
                        except Exception as ex:
                            erros.append(u'{} ({} - Tipo): {}'.format(l.Nome, it.NomeTipo, erro_amigavel(ex)))
                    if ok_tipo > 0:
                        gravados += 1
                else:
                    ok_inst = 0
                    for inst in instancias:
                        p = inst.LookupParameter(l.Nome)
                        if p is None:
                            continue
                        try:
                            _gravar_valor_param(p, l.Valor)
                            ok_inst += 1
                        except Exception as ex:
                            erros.append(u'{} (#{}): {}'.format(l.Nome, eid_value(inst.Id), erro_amigavel(ex)))
                            break
                    if ok_inst > 0:
                        gravados += 1
            if t.Commit() != DB.TransactionStatus.Committed:
                raise Exception(u'O Revit não confirmou a gravação.')
        except Exception:
            if t.HasStarted() and not t.HasEnded():
                t.RollBack()
            raise

        self._recarregar_parametros()
        if erros:
            forms.alert(u'Gravados: {}\n\nErros:\n{}'.format(gravados, u'\n'.join(erros[:10])),
                        title=NOME_FERRAMENTA)
        self.TxtStatusRodape.Text = u'{} parâmetro(s) gravado(s) no Revit.'.format(gravados)


def main():
    itens = coletar_familias_lancadas()
    if not itens:
        forms.alert(u'Nenhuma família lançada encontrada no projeto ativo.', title=NOME_FERRAMENTA)
        return
    tabelas = coletar_tabelas_projeto()
    win = JanelaEditorFamilias(itens, tabelas)
    win.ShowDialog()


if __name__ == '__main__':
    main()
