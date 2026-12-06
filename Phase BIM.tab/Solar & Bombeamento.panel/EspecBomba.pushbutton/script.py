# -*- coding: utf-8 -*-
#
# Phase - Revit pyRevit Extension
# Copyright (C) 2026 Nynsu
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# SPDX-License-Identifier: GPL-3.0-or-later
"""Descrição da bomba - lista as bombas do projeto, edita os dados da bomba escolhida e
grava "Descrição do Material" da bomba e do quadro de comando (QCB), juntos ou um por vez.

Ambiente-alvo: Autodesk Revit 2026 + pyRevit (motor IronPython 2.7).
A interface (ui.xaml) é carregada por pyrevit.forms.WPFWindow.

Organização do arquivo:
    1. Importações e constantes
    2. Utilidades
    3. Dados do Revit
    4. Parâmetro "Descrição do Material"
    5. Janela: montagem e destino da gravação
    6. Janela: gravação e painel de resultado
    7. main()
"""

# ==========================================================================
# 1. IMPORTAÇÕES E CONSTANTES
# ==========================================================================
import codecs
import hashlib
import io
import json
import math
import os
import re
import tempfile
import datetime

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

import System
from System.Collections.Generic import List
from System.Windows import FontStyles, FontWeights, Visibility
from System.Windows.Controls import Control
from System.Windows.Input import Key, Keyboard, ModifierKeys
from System.Windows.Media import Brushes, Color, SolidColorBrush

from pyrevit import revit, DB, UI, forms, script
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

try:
    from Autodesk.Revit.Exceptions import OperationCanceledException
except Exception:
    OperationCanceledException = None

doc = revit.doc
uidoc = revit.uidoc

try:
    text_type = unicode  # noqa: F821  (IronPython 2.7)
except NameError:
    text_type = str

NOME_FERRAMENTA = u'Descrição da bomba'
XAML_FILE = script.get_bundle_file('ui.xaml')

PARAM_DESCRICAO = u'Descrição do Material'
PARAM_MARCA = u'Marca'
PARAM_MODELO = u'Modelo'
GRUPO_COMPARTILHADO = u'pyRevit_Bombas'
SEM_VALOR = u'—'             # parâmetro sem valor legível: bloqueia a gravação

PARAMETROS_BOMBA = [
    [u'Fase', u'Fase (padrão)'],
    [u'Tensão', u'Tensão (padrão)'],
    [u'Potência_HP', u'Potência_HP (padrão)'],
    [u'Vazão', u'Vazão (padrão)'],
    [u'MCA', u'MCA (padrão)'],
    [u'Corrente_Datasheet', u'Corrente_Datasheet (padrão)', u'Corrente Nominal', u'Corrente'],
    [u'FP_Fator de Potência', u'FP_Fator de Potência (padrão)', u'Fator de Potência', u'Fator de Potência (padrão)'],
    [u'Rendimento (%)', u'Rendimento (%) (padrão)', u'Rendimento', u'Rendimento (padrão)'],
    [u'Profundidade da bomba', u'Profundidade da Bomba', u'Profundidade_Bomba',
     u'Profundidade Bomba', u'Profundidade', u'Pbomba', u'P_bomba'],
]
# chave, nomes do parâmetro, rótulo, casas decimais (Fase é tratada à parte)
DADOS = [
    ('Tensao', PARAMETROS_BOMBA[1], u'Tensão', None),
    ('Potencia', PARAMETROS_BOMBA[2], u'Potência', 1),
    ('Vazao', PARAMETROS_BOMBA[3], u'Vazão', None),
    ('MCA', PARAMETROS_BOMBA[4], u'MCA', None),
    ('Corrente', PARAMETROS_BOMBA[5], u'Corrente (A)', 2),
    ('FatorPotencia', PARAMETROS_BOMBA[6], u'Fator de Potência', 2),
    ('Rendimento', PARAMETROS_BOMBA[7], u'Rendimento (%)', 1),
    ('Profundidade', PARAMETROS_BOMBA[8], u'Profundidade (m)', None),
]
ROTULO_FASE = u'Fase'
INDICE_FASE = {u'1': 0, u'3': 1}    # Fase numérica <-> lista da janela

NOME_TABELA_ELETRODOS = u'Quantitativo de Cabos - Eletrodos de Nível'
MODELO_VISTA_TABELA_ELETRODOS = u'ELÉTRICO (GERAL) - TABELAS'
SECAO_CABO_ELETRODOS = u'2,5 mm²'
TIPO_CABO_ELETRODOS = u'CABO UNIPOLAR, HEPR/EPR, 0,6/1 kV'

PARAM_CABO_NE = u'Cabo Eletrodo NE'
PARAM_CABO_ND = u'Cabo Eletrodo ND'
PARAM_CABO_REF = u'Cabo Eletrodo REF'
PARAM_CABO_TOTAL = u'Cabo Eletrodos Total'
PARAM_SECAO_CABO = u'Seção Cabo Eletrodos'
PARAM_TIPO_CABO = u'Tipo Cabo Eletrodos'
PARAM_PROF_NE = u'Profundidade Eletrodo NE'
PARAM_PROF_ND = u'Profundidade Eletrodo ND'
PARAM_PROF_REF = u'Profundidade Eletrodo REF'
PARAM_DIST_H_POCO = u'Distância Horizontal QCB-Poço'
PARAM_METODO_LOC = u'Método de Localização'
PARAM_BOMBA_ASSOC = u'Bomba Associada'

PARAMETROS_PROFUNDIDADE_BOMBA = [
    u'Profundidade da bomba',
    u'Profundidade da Bomba',
    u'Profundidade_Bomba',
    u'Profundidade Bomba',
    u'Profundidade',
    u'Pbomba',
    u'P_bomba',
]

PARAMETROS_ELETRODOS_QCB = [
    (PARAM_CABO_NE, 'length'),
    (PARAM_CABO_ND, 'length'),
    (PARAM_CABO_REF, 'length'),
    (PARAM_CABO_TOTAL, 'length'),
    (PARAM_SECAO_CABO, 'text'),
    (PARAM_TIPO_CABO, 'text'),
    (PARAM_PROF_NE, 'length'),
    (PARAM_PROF_ND, 'length'),
    (PARAM_PROF_REF, 'length'),
    (PARAM_DIST_H_POCO, 'length'),
    (PARAM_METODO_LOC, 'text'),
    (PARAM_BOMBA_ASSOC, 'text'),
]


def brush(hexa):
    h = hexa.lstrip('#')
    return SolidColorBrush(Color.FromRgb(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)))


COR_DICA = brush('#5A6778')
COR_ERRO = brush('#A93232')
BG_SEM_VALOR = brush('#FFF3CD')
BORDA_SEM_VALOR = brush('#E0A800')
BG_BLOQUEADO = brush('#EDEDED')


# ==========================================================================
# 2. UTILIDADES
# ==========================================================================
def to_text(value):
    if value is None:
        return u''
    try:
        return text_type(value)
    except Exception:
        try:
            return text_type(str(value))
        except Exception:
            return u''


def eid_value(element_id):
    """Inteiro de um ElementId (Revit 2026: ElementId.Value, Int64)."""
    try:
        return int(element_id.Value)
    except Exception:
        return -1


def natural_key(text):
    """Ordenação natural: 'B-2' antes de 'B-10'."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', to_text(text))]


def valor_numero(texto):
    """Número digitado (aceita vírgula ou ponto). None se inválido."""
    try:
        return float(to_text(texto).strip().replace(u',', u'.'))
    except ValueError:
        return None


def sem_valor(texto):
    """Vazio, não lido ou zero: o campo fica destacado."""
    t = to_text(texto).strip()
    return t in (u'', SEM_VALOR, u'Indefinida') or valor_numero(t) == 0


def sanitize_filename(nome, padrao=u'Sem_nome'):
    limpo = re.sub(u'[\\\\/:*?"<>|]', u'_', to_text(nome)).strip(u' .')
    return limpo or padrao


def nome_elemento(el):
    """Nome legível: 'Família : Tipo' ou o nome do elemento."""
    try:
        tipo = doc.GetElement(el.GetTypeId())
        if tipo is not None and hasattr(tipo, 'FamilyName'):
            return u'{} : {}'.format(to_text(tipo.FamilyName), to_text(DB.Element.Name.GetValue(tipo)))
    except Exception:
        pass
    try:
        return to_text(DB.Element.Name.GetValue(el)) or to_text(el.Category.Name)
    except Exception:
        return u'—'


class LinhaProblema(object):
    """Linha da tabela de problemas. Guarda o id e o nome, não o objeto."""

    def __init__(self, el, problema):
        self.eid = None
        self.Id = u'—'
        self.Elemento = u'—'
        if el is not None:
            try:
                self.eid = eid_value(el.Id)
                self.Id = to_text(self.eid)
                self.Elemento = nome_elemento(el)
            except Exception:
                pass
        self.Problema = to_text(problema)

    def elemento(self):
        """Busca o elemento de novo pelo id (None se ele não existe mais)."""
        if self.eid is None:
            return None
        try:
            el = doc.GetElement(DB.ElementId(System.Int64(self.eid)))
            return el if el is not None and el.IsValidObject else None
        except Exception:
            return None


# ==========================================================================
# 3. DADOS DO REVIT
# ==========================================================================
def localizar_dado(el, elem_type, nomes):
    """(parâmetro, está_no_tipo): instância antes do tipo, preferindo o que tem valor."""
    reserva = None
    for holder, no_tipo in ((el, False), (elem_type, True)):
        if not holder:
            continue
        for nome in nomes:
            p = holder.LookupParameter(nome)
            if p is None:
                continue
            if p.HasValue:
                return p, no_tipo
            if reserva is None:
                reserva = (p, no_tipo)
    return reserva or (None, False)


def localizar_profundidade_param(el, elem_type, nomes):
    """Localiza parâmetro de profundidade customizado ou cai para Elevação do nível (negativa)."""
    p, no_tipo = localizar_dado(el, elem_type, nomes)
    if p is not None:
        return p, no_tipo, False
    if el is not None:
        for bip in (DB.BuiltInParameter.INSTANCE_FREE_HOST_OFFSET_PARAM,
                    DB.BuiltInParameter.INSTANCE_ELEVATION_PARAM):
            try:
                p_el = el.get_Parameter(bip)
                if p_el is not None and not p_el.IsReadOnly:
                    return p_el, False, True
            except Exception:
                continue
    return None, False, False


def valor_bruto(p):
    if p is None or not p.HasValue:
        return None
    if p.StorageType == DB.StorageType.Integer:
        return to_text(p.AsInteger())
    if p.StorageType == DB.StorageType.Double:
        return to_text(p.AsValueString() or p.AsDouble() or u'')
    if p.StorageType == DB.StorageType.String:
        return p.AsString() or u''
    return None


def escrever_valor(p, texto):
    """Grava o valor digitado conforme o tipo de dado do parâmetro. Chamar com transação aberta."""
    if p.StorageType == DB.StorageType.String:
        ok = p.Set(texto)
    elif p.StorageType == DB.StorageType.Integer:
        ok = p.Set(int(valor_numero(texto)))
    else:
        # SetValueString usa a unidade e o separador decimal do projeto
        virgula = doc.GetUnits().DecimalSymbol == DB.DecimalSymbol.Comma
        ajustado = texto.replace(u'.', u',') if virgula else texto.replace(u',', u'.')
        ok = False
        if p.Definition and p.Definition.Name in (u'Vazão', u'Vazão (padrão)') and u'm' not in ajustado.lower():
            ok = p.SetValueString(ajustado + u' m³/h')
        if not ok and p.Definition:
            try:
                if p.Definition.GetDataType() == DB.SpecTypeId.Length and u'm' not in ajustado.lower():
                    ok = p.SetValueString(ajustado + u' m')
            except Exception:
                pass
        if not ok:
            ok = p.SetValueString(ajustado)
        if not ok and p.Definition.GetDataType() == DB.SpecTypeId.Number:
            ok = p.Set(valor_numero(texto))
    if not ok:
        raise Exception(u'O Revit não aceitou o valor "{}".'.format(texto))


def format_number(val_str, decimals=None):
    """Limpa as unidades do Revit e formata o número com vírgula."""
    if not val_str:
        return SEM_VALOR
    match = re.search(r'[-+]?\d*[.,]?\d+', val_str)
    if not match:
        return val_str.strip()

    num = float(match.group(0).replace(u',', u'.'))
    if decimals is not None:
        return (u'{0:.' + to_text(decimals) + u'f}').format(num).replace(u'.', u',')

    if num.is_integer():
        return to_text(int(num))
    return u'{:.2f}'.format(num).rstrip(u'0').rstrip(u'.').replace(u'.', u',')


def texto_parametro(el, bip):
    p = el.get_Parameter(bip)
    return p.AsString().strip() if (p and p.AsString()) else u''


def coletar_quadros_projeto():
    """Quadros elétricos que começam com 'Quadro' (no nome do painel ou da família)."""
    coletor = DB.FilteredElementCollector(doc)\
        .OfCategory(DB.BuiltInCategory.OST_ElectricalEquipment)\
        .WhereElementIsNotElementType()\
        .ToElements()

    quadros = []
    for elem in coletor:
        nome = texto_parametro(elem, DB.BuiltInParameter.RBS_ELEC_PANEL_NAME)
        if not nome:
            p_alt = elem.LookupParameter(u'Nome do painel')
            nome = p_alt.AsString().strip() if (p_alt and p_alt.AsString()) else u''
        if not nome:
            nome = texto_parametro(elem, DB.BuiltInParameter.ALL_MODEL_MARK)

        elem_type = doc.GetElement(elem.GetTypeId())
        tipo_nome = u''
        fam_nome = u''
        if elem_type:
            try:
                tipo_nome = elem_type.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM).AsString() or u''
            except Exception:
                tipo_nome = u''
            fam_nome = getattr(elem_type, 'FamilyName', u'') or u''

        fam_low = fam_nome.strip().lower()
        nome_low = nome.strip().lower()
        eh_quadro_ou_painel = any(
            txt.startswith(pref)
            for txt in (nome_low, fam_low)
            for pref in (u'quadro', u'painel')
        )
        if not eh_quadro_ou_painel:
            continue

        if nome:
            if fam_nome:
                exibir = (u'{} ({} - {})'.format(nome, fam_nome, tipo_nome) if tipo_nome
                          else u'{} ({})'.format(nome, fam_nome))
            else:
                exibir = nome
        else:
            detalhe = u'{} {}'.format(fam_nome, tipo_nome).strip()
            exibir = u'Quadro [Id: {}] {}'.format(eid_value(elem.Id), detalhe).strip()
        quadros.append((exibir, elem))

    quadros.sort(key=lambda q: q[0].lower())
    return quadros


ORDEM_CARCACA = {'A': 0, 'B': 1, 'C': 2, 'D': 3, 'E': 4, 'F': 5, 'G': 6}

TABELA_CFW500_220V = [
    {'modelo': u'CFW500A01P6S2NB20H03SDG2', 'corrente_nominal_inversor_a': 1.6, 'carcaca': 'A'},
    {'modelo': u'CFW500A02P6S2NB20H03SDG2', 'corrente_nominal_inversor_a': 2.6, 'carcaca': 'A'},
    {'modelo': u'CFW500A04P3S2NB20H03SDG2', 'corrente_nominal_inversor_a': 4.3, 'carcaca': 'A'},
    {'modelo': u'CFW500A07P0S2NB20H03SDG2', 'corrente_nominal_inversor_a': 7.0, 'carcaca': 'A'},
    {'modelo': u'CFW500B07P3B2DB20H03SDG2', 'corrente_nominal_inversor_a': 7.3, 'carcaca': 'B'},
    {'modelo': u'CFW500A09P6T2NB20H03SDG2', 'corrente_nominal_inversor_a': 9.6, 'carcaca': 'A'},
    {'modelo': u'CFW500B10P0B2DB20H03SDG2', 'corrente_nominal_inversor_a': 10.0, 'carcaca': 'B'},
    {'modelo': u'CFW500B16P0T2DB20H03SDG2', 'corrente_nominal_inversor_a': 16.0, 'carcaca': 'B'},
    {'modelo': u'CFW500C24P0T2DB20H03SDG2', 'corrente_nominal_inversor_a': 24.0, 'carcaca': 'C'},
    {'modelo': u'CFW500D28P0T2DB20H03SDG2', 'corrente_nominal_inversor_a': 28.0, 'carcaca': 'D'},
    {'modelo': u'CFW500D33P0T2DB20H03SDG2', 'corrente_nominal_inversor_a': 33.0, 'carcaca': 'D'},
    {'modelo': u'CFW500D47P0T2DB20H03SDG2', 'corrente_nominal_inversor_a': 47.0, 'carcaca': 'D'},
    {'modelo': u'CFW500E56P0T2DB20H03SDG2', 'corrente_nominal_inversor_a': 56.0, 'carcaca': 'E'},
]

TABELA_CFW500_380V = [
    {'modelo': u'CFW500A01P6T4NB20H03SDG2', 'corrente_nominal_inversor_a': 1.6, 'carcaca': 'A'},
    {'modelo': u'CFW500A02P6T4NB20H03SDG2', 'corrente_nominal_inversor_a': 2.6, 'carcaca': 'A'},
    {'modelo': u'CFW500B02P6T4DB20H03SDG2', 'corrente_nominal_inversor_a': 2.6, 'carcaca': 'B'},
    {'modelo': u'CFW500A04P3T4NB20H03SDG2', 'corrente_nominal_inversor_a': 4.3, 'carcaca': 'A'},
    {'modelo': u'CFW500B04P3T4DB20H03SDG2', 'corrente_nominal_inversor_a': 4.3, 'carcaca': 'B'},
    {'modelo': u'CFW500A06P1T4NB20H03SDG2', 'corrente_nominal_inversor_a': 6.1, 'carcaca': 'A'},
    {'modelo': u'CFW500B06P5T4DB20H03SDG2', 'corrente_nominal_inversor_a': 6.5, 'carcaca': 'B'},
    {'modelo': u'CFW500B10P0T4DB20H03SDG2', 'corrente_nominal_inversor_a': 10.0, 'carcaca': 'B'},
    {'modelo': u'CFW500C14P0T4DB20H03SDG2', 'corrente_nominal_inversor_a': 14.0, 'carcaca': 'C'},
    {'modelo': u'CFW500C16P0T4DB20H03SDG2', 'corrente_nominal_inversor_a': 16.0, 'carcaca': 'C'},
    {'modelo': u'CFW500D24P0T4DB20H03SDG2', 'corrente_nominal_inversor_a': 24.0, 'carcaca': 'D'},
    {'modelo': u'CFW500D31P0T4DB20H03SDG2', 'corrente_nominal_inversor_a': 31.0, 'carcaca': 'D'},
    {'modelo': u'CFW500E39P0T4DB20H03SDG2', 'corrente_nominal_inversor_a': 39.0, 'carcaca': 'E'},
    {'modelo': u'CFW500E49P0T4DB20H03SDG2', 'corrente_nominal_inversor_a': 49.0, 'carcaca': 'E'},
    {'modelo': u'CFW500F77P0T4DB20H03SDG2', 'corrente_nominal_inversor_a': 77.0, 'carcaca': 'F'},
    {'modelo': u'CFW500F88P0T4DB20H03SDG2', 'corrente_nominal_inversor_a': 88.0, 'carcaca': 'F'},
    {'modelo': u'CFW500F0105T4DB20H03SDG2', 'corrente_nominal_inversor_a': 105.0, 'carcaca': 'F'},
    {'modelo': u'CFW500G0142T4DB20H03SDG2', 'corrente_nominal_inversor_a': 142.0, 'carcaca': 'G'},
    {'modelo': u'CFW500G0180T4DB20H03SDG2', 'corrente_nominal_inversor_a': 180.0, 'carcaca': 'G'},
    {'modelo': u'CFW500G0211T4DB20H03SDG2', 'corrente_nominal_inversor_a': 211.0, 'carcaca': 'G'},
]


def selecionar_inversor_cfw500(corrente_bomba_raw, classe_tensao_raw):
    """Seleciona o modelo WEG CFW500 Solar Drive IP20 conforme corrente nominal e tensão (220/380 V)."""
    if corrente_bomba_raw is None or to_text(corrente_bomba_raw).strip() == u'':
        return None, u'Informe a corrente nominal da bomba (A).'
    corrente_bomba = valor_numero(to_text(corrente_bomba_raw))
    if corrente_bomba is None or corrente_bomba <= 0:
        return None, u'Corrente nominal da bomba inválida (deve ser > 0 A).'

    v_num = valor_numero(to_text(classe_tensao_raw))
    if v_num is None or int(round(v_num)) not in (220, 380):
        return None, u'Classe de tensão deve ser 220 V ou 380 V.'
    classe_v = int(round(v_num))

    tabela = TABELA_CFW500_220V if classe_v == 220 else TABELA_CFW500_380V
    ordenadas = [item for _, item in sorted(
        enumerate(tabela),
        key=lambda par: (par[1]['corrente_nominal_inversor_a'], ORDEM_CARCACA.get(par[1]['carcaca'], 99), par[0])
    )]

    corrente_ref = corrente_bomba * 1.20
    for item in ordenadas:
        i_inv = item['corrente_nominal_inversor_a']
        if i_inv >= corrente_ref - 1e-12:
            return {
                'modelo': item['modelo'],
                'corrente_nominal_inversor_a': i_inv,
                'carcaca': item['carcaca'],
                'classe_tensao_v': classe_v,
                'corrente_referencia_a': corrente_ref,
                'status': u'ATENDE',
                'diferenca_abs_a': 0.0,
                'diferenca_pct': 0.0,
            }, None

        diff_abs = corrente_ref - i_inv
        diff_pct = (diff_abs / corrente_ref) * 100.0
        if i_inv > corrente_bomba and diff_abs <= 0.10 + 1e-9 and diff_pct <= 1.0 + 1e-9:
            return {
                'modelo': item['modelo'],
                'corrente_nominal_inversor_a': i_inv,
                'carcaca': item['carcaca'],
                'classe_tensao_v': classe_v,
                'corrente_referencia_a': corrente_ref,
                'status': u'ATENDE_COM_TOLERANCIA',
                'diferenca_abs_a': diff_abs,
                'diferenca_pct': diff_pct,
            }, None

    return None, (
        u'Nenhum modelo CFW500 {} V atende à corrente de referência {:.2f} A.'
        .format(classe_v, corrente_ref).replace(u'.', u','))


# Espelho exato de INVT_GD100_PV_RAW / INVT_DRIVES (Phase-Solar/src/data/drivesSolares.ts)
TABELA_INVT_GD100_PV = [
    # 1PH 220V Input / 1PH 220V Output (-SS2) -> 220 V, 1 fase
    {'modelo': u'GD100-0R4G-SS2-PV', 'serie': u'SS2', 'hv': False, 'tensao_saida_v': 220, 'fases_saida': 1, 'corrente_nominal_inversor_a': 4.2, 'kw': 0.4, 'hp': 0.5},
    {'modelo': u'GD100-0R7G-SS2-PV', 'serie': u'SS2', 'hv': False, 'tensao_saida_v': 220, 'fases_saida': 1, 'corrente_nominal_inversor_a': 7.2, 'kw': 0.75, 'hp': 1.0},
    {'modelo': u'GD100-1R5G-SS2-PV', 'serie': u'SS2', 'hv': False, 'tensao_saida_v': 220, 'fases_saida': 1, 'corrente_nominal_inversor_a': 10.2, 'kw': 1.5, 'hp': 2.0},
    {'modelo': u'GD100-2R2G-SS2-PV', 'serie': u'SS2', 'hv': False, 'tensao_saida_v': 220, 'fases_saida': 1, 'corrente_nominal_inversor_a': 14.0, 'kw': 2.2, 'hp': 3.0},
    {'modelo': u'GD100-2R2G-SS2-PV H', 'serie': u'SS2', 'hv': True, 'tensao_saida_v': 220, 'fases_saida': 1, 'corrente_nominal_inversor_a': 14.0, 'kw': 2.2, 'hp': 3.0},
    {'modelo': u'GD100-004G-SS2-PV H', 'serie': u'SS2', 'hv': True, 'tensao_saida_v': 220, 'fases_saida': 1, 'corrente_nominal_inversor_a': 32.0, 'kw': 4.0, 'hp': 5.5},

    # 1PH 220V Input / 3PH 220V Output (-S2) -> 220 V, 3 fases
    {'modelo': u'GD100-0R4G-S2-PV', 'serie': u'S2', 'hv': False, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 2.5, 'kw': 0.4, 'hp': 0.5},
    {'modelo': u'GD100-0R7G-S2-PV', 'serie': u'S2', 'hv': False, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 4.2, 'kw': 0.75, 'hp': 1.0},
    {'modelo': u'GD100-1R5G-S2-PV', 'serie': u'S2', 'hv': False, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 7.5, 'kw': 1.5, 'hp': 2.0},
    {'modelo': u'GD100-2R2G-S2-PV', 'serie': u'S2', 'hv': False, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 10.0, 'kw': 2.2, 'hp': 3.0},
    {'modelo': u'GD100-2R2G-S2-PV H', 'serie': u'S2', 'hv': True, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 10.0, 'kw': 2.2, 'hp': 3.0},
    {'modelo': u'GD100-004G-S2-PV H', 'serie': u'S2', 'hv': True, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 16.0, 'kw': 4.0, 'hp': 5.5},

    # 3PH 220V (-2) -> 220 V, 3 fases
    {'modelo': u'GD100-1R5G-2-PV', 'serie': u'2', 'hv': False, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 7.5, 'kw': 1.5, 'hp': 2.0},
    {'modelo': u'GD100-2R2G-2-PV', 'serie': u'2', 'hv': False, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 10.0, 'kw': 2.2, 'hp': 3.0},
    {'modelo': u'GD100-004G-2-PV', 'serie': u'2', 'hv': False, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 16.0, 'kw': 4.0, 'hp': 5.5},
    {'modelo': u'GD100-5R5G-2-PV', 'serie': u'2', 'hv': False, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 20.0, 'kw': 5.5, 'hp': 7.5},
    {'modelo': u'GD100-7R5G-2-PV', 'serie': u'2', 'hv': False, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 30.0, 'kw': 7.5, 'hp': 10.0},
    {'modelo': u'GD100-2R2G-2-PV H', 'serie': u'2', 'hv': True, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 10.0, 'kw': 2.2, 'hp': 3.0},
    {'modelo': u'GD100-004G-2-PV H', 'serie': u'2', 'hv': True, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 16.0, 'kw': 4.0, 'hp': 5.5},
    {'modelo': u'GD100-5R5G-2-PV H', 'serie': u'2', 'hv': True, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 20.0, 'kw': 5.5, 'hp': 7.5},
    {'modelo': u'GD100-7R5G-2-PV H', 'serie': u'2', 'hv': True, 'tensao_saida_v': 220, 'fases_saida': 3, 'corrente_nominal_inversor_a': 30.0, 'kw': 7.5, 'hp': 10.0},

    # 3PH 380V (-4 padrão 800Vcc) -> 380 V, 3 fases
    {'modelo': u'GD100-0R7G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 2.5, 'kw': 0.75, 'hp': 1.0},
    {'modelo': u'GD100-1R5G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 4.2, 'kw': 1.5, 'hp': 2.0},
    {'modelo': u'GD100-2R2G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 5.5, 'kw': 2.2, 'hp': 3.0},
    {'modelo': u'GD100-004G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 9.5, 'kw': 4.0, 'hp': 5.5},
    {'modelo': u'GD100-5R5G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 14.0, 'kw': 5.5, 'hp': 7.5},
    {'modelo': u'GD100-7R5G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 18.5, 'kw': 7.5, 'hp': 10.0},
    {'modelo': u'GD100-011G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 25.0, 'kw': 11.0, 'hp': 15.0},
    {'modelo': u'GD100-015G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 32.0, 'kw': 15.0, 'hp': 20.0},
    {'modelo': u'GD100-018G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 38.0, 'kw': 18.5, 'hp': 25.0},
    {'modelo': u'GD100-022G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 45.0, 'kw': 22.0, 'hp': 30.0},
    {'modelo': u'GD100-030G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 60.0, 'kw': 30.0, 'hp': 41.0},
    {'modelo': u'GD100-037G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 75.0, 'kw': 37.0, 'hp': 50.0},
    {'modelo': u'GD100-045G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 92.0, 'kw': 45.0, 'hp': 61.0},
    {'modelo': u'GD100-055G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 115.0, 'kw': 55.0, 'hp': 73.0},
    {'modelo': u'GD100-075G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 150.0, 'kw': 75.0, 'hp': 100.0},
    {'modelo': u'GD100-090G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 180.0, 'kw': 90.0, 'hp': 120.0},
    {'modelo': u'GD100-110G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 215.0, 'kw': 110.0, 'hp': 147.0},
    {'modelo': u'GD100-132G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 260.0, 'kw': 132.0, 'hp': 177.0},
    {'modelo': u'GD100-160G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 305.0, 'kw': 160.0, 'hp': 214.0},
    {'modelo': u'GD100-185G-4-PV', 'serie': u'4', 'hv': False, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 340.0, 'kw': 185.0, 'hp': 248.0},

    # 3PH 380V (-4 HV 900Vcc) -> 380 V, 3 fases
    {'modelo': u'GD100-2R2G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 5.5, 'kw': 2.2, 'hp': 3.0},
    {'modelo': u'GD100-004G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 9.5, 'kw': 4.0, 'hp': 5.5},
    {'modelo': u'GD100-5R5G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 14.0, 'kw': 5.5, 'hp': 7.5},
    {'modelo': u'GD100-7R5G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 18.5, 'kw': 7.5, 'hp': 10.0},
    {'modelo': u'GD100-011G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 25.0, 'kw': 11.0, 'hp': 15.0},
    {'modelo': u'GD100-015G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 32.0, 'kw': 15.0, 'hp': 20.0},
    {'modelo': u'GD100-018G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 38.0, 'kw': 18.5, 'hp': 25.0},
    {'modelo': u'GD100-022G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 45.0, 'kw': 22.0, 'hp': 30.0},
    {'modelo': u'GD100-030G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 60.0, 'kw': 30.0, 'hp': 41.0},
    {'modelo': u'GD100-037G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 75.0, 'kw': 37.0, 'hp': 50.0},
    {'modelo': u'GD100-045G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 92.0, 'kw': 45.0, 'hp': 61.0},
    {'modelo': u'GD100-055G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 115.0, 'kw': 55.0, 'hp': 73.0},
    {'modelo': u'GD100-075G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 150.0, 'kw': 75.0, 'hp': 100.0},
    {'modelo': u'GD100-090G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 180.0, 'kw': 90.0, 'hp': 120.0},
    {'modelo': u'GD100-110G-4-PV H', 'serie': u'4', 'hv': True, 'tensao_saida_v': 380, 'fases_saida': 3, 'corrente_nominal_inversor_a': 215.0, 'kw': 110.0, 'hp': 147.0},
]


def selecionar_inversor_invt(corrente_bomba_raw, classe_tensao_raw, fases_saida=3):
    """Seleciona o modelo INVT GD100-PV IP20 por corte direto da corrente nominal (fator 1.0, sem tolerância)."""
    if corrente_bomba_raw is None or to_text(corrente_bomba_raw).strip() == u'':
        return None, u'Informe a corrente nominal da bomba (A).'
    corrente_bomba = valor_numero(to_text(corrente_bomba_raw))
    if corrente_bomba is None or corrente_bomba <= 0:
        return None, u'Corrente nominal da bomba inválida (deve ser > 0 A).'

    v_num = valor_numero(to_text(classe_tensao_raw))
    if v_num is None or int(round(v_num)) not in (220, 380):
        return None, u'Classe de tensão deve ser 220 V ou 380 V.'
    classe_v = int(round(v_num))

    fases = 1 if int(fases_saida) == 1 else 3
    candidatos = [
        (idx, item) for idx, item in enumerate(TABELA_INVT_GD100_PV)
        if item['tensao_saida_v'] == classe_v and item['fases_saida'] == fases
    ]
    if not candidatos:
        fase_lbl = u'monofásico (1Ø)' if fases == 1 else u'trifásico (3Ø)'
        return None, u'Nenhum modelo INVT GD100-PV {} V {} disponível.'.format(classe_v, fase_lbl)

    ordenadas = [item for _, item in sorted(
        candidatos,
        key=lambda par: (par[1]['corrente_nominal_inversor_a'], par[1]['hp'], 1 if par[1]['hv'] else 0, par[0])
    )]

    for item in ordenadas:
        i_inv = item['corrente_nominal_inversor_a']
        if i_inv >= corrente_bomba - 1e-12:
            return {
                'modelo': item['modelo'],
                'serie': item['serie'],
                'hv': item['hv'],
                'corrente_nominal_inversor_a': i_inv,
                'classe_tensao_v': classe_v,
                'fases_saida': fases,
                'kw': item['kw'],
                'hp': item['hp'],
                'corrente_bomba_a': corrente_bomba,
                'status': u'ATENDE',
            }, None

    fase_lbl = u'1Ø' if fases == 1 else u'3Ø'
    return None, (
        u'Nenhum modelo INVT GD100-PV {} V ({}) atende à corrente nominal {:.2f} A.'
        .format(classe_v, fase_lbl, corrente_bomba).replace(u'.', u','))


CATALOGO_DEYE_HIBRIDO = [
    {'modelo': u'SUN-3K-SG06LP1-EU-BM1', 'pot_kw': u'3', 'rede_ca': u'Monofásico 220 V', 'mppts': u'1 MPPT (18 A)', 'bat_v': u'48', 'ip': u'IP65'},
    {'modelo': u'SUN-5K-SG06LP1-EU-BM2', 'pot_kw': u'5', 'rede_ca': u'Monofásico 220 V', 'mppts': u'2 MPPTs (18+18 A)', 'bat_v': u'48', 'ip': u'IP65'},
    {'modelo': u'SUN-6K-SG06LP1-EU-BM2', 'pot_kw': u'6', 'rede_ca': u'Monofásico 220 V', 'mppts': u'2 MPPTs (18+18 A)', 'bat_v': u'48', 'ip': u'IP65'},
    {'modelo': u'SUN-8K-SG06LP1-EU-BM3', 'pot_kw': u'8', 'rede_ca': u'Monofásico 220 V', 'mppts': u'3 MPPTs (36+18+18 A)', 'bat_v': u'48', 'ip': u'IP65'},
    {'modelo': u'SUN-10K-SG06LP1-EU-BM3', 'pot_kw': u'10', 'rede_ca': u'Monofásico 220 V', 'mppts': u'3 MPPTs (36+36+18 A)', 'bat_v': u'48', 'ip': u'IP65'},
    {'modelo': u'SUN-12K-SG06LP1-EU-BM3', 'pot_kw': u'12', 'rede_ca': u'Monofásico 220 V', 'mppts': u'3 MPPTs (36+36+18 A)', 'bat_v': u'48', 'ip': u'IP65'},
    {'modelo': u'SUN-16K-SG01LP1-EU', 'pot_kw': u'16', 'rede_ca': u'Monofásico 220 V', 'mppts': u'3 MPPTs (32+32+32 A)', 'bat_v': u'48', 'ip': u'IP65'},
    {'modelo': u'SUN-5K-SG01LP1-US', 'pot_kw': u'5', 'rede_ca': u'Bifásico 127/220 V', 'mppts': u'2 MPPTs (13+13 A)', 'bat_v': u'48', 'ip': u'IP65'},
    {'modelo': u'SUN-8K-SG01LP1-US', 'pot_kw': u'8', 'rede_ca': u'Bifásico 127/220 V', 'mppts': u'2 MPPTs (26+26 A)', 'bat_v': u'48', 'ip': u'IP65'},
    {'modelo': u'SUN-8K-SG05LP3-EU-SM2', 'pot_kw': u'8', 'rede_ca': u'Trifásico 220/380 V', 'mppts': u'2 MPPTs (26+26 A)', 'bat_v': u'48', 'ip': u'IP65'},
    {'modelo': u'SUN-10K-SG05LP3-EU-SM2', 'pot_kw': u'10', 'rede_ca': u'Trifásico 220/380 V', 'mppts': u'2 MPPTs (26+26 A)', 'bat_v': u'48', 'ip': u'IP65'},
    {'modelo': u'SUN-12K-SG05LP3-EU-SM2', 'pot_kw': u'12', 'rede_ca': u'Trifásico 220/380 V', 'mppts': u'2 MPPTs (26+26 A)', 'bat_v': u'48', 'ip': u'IP65'},
    {'modelo': u'SUN-15K-SG05LP3-EU-SM2', 'pot_kw': u'15', 'rede_ca': u'Trifásico 220/380 V', 'mppts': u'2 MPPTs (36+36 A)', 'bat_v': u'48', 'ip': u'IP65'},
    {'modelo': u'SUN-20K-SG05LP3-EU-SM2', 'pot_kw': u'20', 'rede_ca': u'Trifásico 220/380 V', 'mppts': u'2 MPPTs (36+36 A)', 'bat_v': u'48', 'ip': u'IP65'},
]


def coletar_inversores_projeto():
    """Coleta instâncias de Inversor de Frequência Solar no projeto."""
    inversores = []
    vistos = set()
    for cat in (DB.BuiltInCategory.OST_ElectricalEquipment, DB.BuiltInCategory.OST_MechanicalEquipment):
        coletor = (DB.FilteredElementCollector(doc)
                   .OfCategory(cat)
                   .WhereElementIsNotElementType())
        for elem in coletor:
            eid = eid_value(elem.Id)
            if eid in vistos:
                continue
            nome = texto_parametro(elem, DB.BuiltInParameter.RBS_ELEC_PANEL_NAME)
            if not nome:
                nome = texto_parametro(elem, DB.BuiltInParameter.ALL_MODEL_MARK)
            elem_type = doc.GetElement(elem.GetTypeId())
            tipo_nome = u''
            fam_nome = u''
            if elem_type is not None:
                try:
                    p_sn = elem_type.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
                    tipo_nome = p_sn.AsString() or u'' if p_sn else u''
                except Exception:
                    tipo_nome = u''
                fam_nome = getattr(elem_type, 'FamilyName', u'') or u''
            tudo = u'{} {} {}'.format(nome, fam_nome, tipo_nome).lower()
            if not any(k in tudo for k in (u'inversor', u'cfw', u'invt', u'gd100', u'deye', u'híbrido', u'hibrido', u'sg05', u'sg06', u'sg01')):
                continue
            if u'quadro' in fam_nome.lower() or u'painel' in fam_nome.lower() or u'caixa' in fam_nome.lower():
                continue
            vistos.add(eid)
            exibir = u'{} ({} - {})'.format(nome or u'Inversor', fam_nome, tipo_nome).strip()
            inversores.append((exibir, elem))
    inversores.sort(key=lambda x: x[0].lower())
    return inversores


def coletar_bombas():
    """Instâncias de família com "bomba" no nome. Os quadros (ex.: "Quadro de Comando de
    Bomba") ficam de fora: eles têm a lista própria."""
    bombas = []
    for el in DB.FilteredElementCollector(doc).OfClass(DB.FamilyInstance):
        try:
            familia = to_text(el.Symbol.Family.Name).strip().lower()
        except Exception:
            continue
        if u'bomba' in familia and not familia.startswith(u'quadro'):
            bombas.append((nome_elemento(el), el))
    bombas.sort(key=lambda b: natural_key(b[0]))
    return bombas


def contar_instancias_do_tipo(el):
    tipo_id = eid_value(el.GetTypeId())
    if el.Category is None:
        return 1
    coletor = DB.FilteredElementCollector(doc).OfCategoryId(el.Category.Id).WhereElementIsNotElementType()
    return len([x for x in coletor if eid_value(x.GetTypeId()) == tipo_id])


# ==========================================================================
# 4. PARÂMETRO "DESCRIÇÃO DO MATERIAL"
# ==========================================================================
def localizar_descricao(el, preferir_tipo):
    """(parâmetro, está_no_tipo). A bomba procura primeiro no tipo; o quadro, na instância."""
    tipo = doc.GetElement(el.GetTypeId())
    ordem = ((tipo, True), (el, False)) if preferir_tipo else ((el, False), (tipo, True))
    for holder, no_tipo in ordem:
        if holder is not None:
            p = holder.LookupParameter(PARAM_DESCRICAO)
            if p is not None:
                return p, no_tipo
    return None, False


def localizar_marca(el, preferir_tipo):
    """Localiza o parâmetro Marca no tipo ou na instância."""
    tipo = doc.GetElement(el.GetTypeId())
    ordem = ((tipo, True), (el, False)) if preferir_tipo else ((el, False), (tipo, True))
    for holder, no_tipo in ordem:
        if holder is not None:
            p = holder.get_Parameter(DB.BuiltInParameter.ALL_MODEL_MARK)
            if p is not None:
                return p, no_tipo
            p = holder.LookupParameter(PARAM_MARCA)
            if p is not None:
                return p, no_tipo
    return None, False


def localizar_modelo(el, preferir_tipo=True):
    """Localiza o parâmetro Modelo (priorizando o tipo, pois ALL_MODEL_MODEL é de tipo no Revit)."""
    tipo = doc.GetElement(el.GetTypeId())
    ordem = ((tipo, True), (el, False))
    for holder, no_tipo in ordem:
        if holder is not None:
            p = holder.get_Parameter(DB.BuiltInParameter.ALL_MODEL_MODEL)
            if p is not None and not p.IsReadOnly:
                return p, no_tipo
            p = holder.LookupParameter(PARAM_MODELO)
            if p is not None and not p.IsReadOnly:
                return p, no_tipo
    return None, False


def criar_parametro_descricao(el):
    """Vincula o parâmetro de tipo à categoria do elemento. Chamar com transação aberta."""
    cat = el.Category
    if cat is None:
        raise Exception(u'O elemento não tem categoria.')

    app = doc.Application
    original_spf = app.SharedParameterFilename
    temp_spf = None
    try:
        if not original_spf or not os.path.exists(original_spf):
            temp_spf = os.path.join(tempfile.gettempdir(), 'pyrevit_temp_sp.txt')
            if not os.path.exists(temp_spf):
                with open(temp_spf, 'w') as f:
                    f.write('# Temporary shared parameter file\n')
            app.SharedParameterFilename = temp_spf

        def_file = app.OpenSharedParameterFile()
        if def_file is None:
            raise Exception(u'Não foi possível abrir o arquivo de parâmetros compartilhados.')

        grupo = def_file.Groups.Item[GRUPO_COMPARTILHADO]
        if grupo is None:
            grupo = def_file.Groups.Create(GRUPO_COMPARTILHADO)
        definicao = grupo.Definitions.Item[PARAM_DESCRICAO]
        if definicao is None:
            definicao = grupo.Definitions.Create(
                DB.ExternalDefinitionCreationOptions(PARAM_DESCRICAO, DB.SpecTypeId.String.Text))

        categorias = app.Create.NewCategorySet()
        categorias.Insert(cat)
        vinculos = doc.ParameterBindings
        if vinculos.Contains(definicao):
            existente = vinculos.Item[definicao]
            if hasattr(existente, 'Categories'):
                for c in existente.Categories:
                    if not categorias.Contains(c):
                        categorias.Insert(c)
            ok = vinculos.ReInsert(definicao, app.Create.NewTypeBinding(categorias), DB.GroupTypeId.IdentityData)
        else:
            ok = vinculos.Insert(definicao, app.Create.NewTypeBinding(categorias), DB.GroupTypeId.IdentityData)
        if not ok:
            raise Exception(u'O Revit não aceitou criar o parâmetro "{}".'.format(PARAM_DESCRICAO))
    finally:
        if temp_spf is not None:      # devolve a configuração do Revit como estava
            try:
                app.SharedParameterFilename = original_spf or u''
            except Exception:
                pass


class SilenciarAvisos(DB.IFailuresPreprocessor):
    """Tira os avisos do Revit da tela e guarda o texto para o painel de resultado."""

    def __init__(self):
        self.avisos = []

    def PreprocessFailures(self, accessor):
        for f in accessor.GetFailureMessages():
            if f.GetSeverity() == DB.FailureSeverity.Warning:
                self.avisos.append(to_text(f.GetDescriptionText()))
                accessor.DeleteWarning(f)
        return DB.FailureProcessingResult.Continue


def _caminho_cache_json_sessao(bomba):
    if bomba is None:
        return None
    chave_raw = u'{}|{}'.format(to_text(doc.Title), eid_value(bomba.Id)).encode('utf-8')
    digest = hashlib.md5(chave_raw).hexdigest()
    return os.path.join(tempfile.gettempdir(), u'phase_bim_especbomba_{}.json'.format(digest))


def _caminho_cache_json_compartilhado():
    titulo = to_text(getattr(doc, 'Title', u'') or u'projeto')
    digest = hashlib.md5(titulo.encode('utf-8')).hexdigest()
    return os.path.join(tempfile.gettempdir(), u'phase_bim_solar_shared_{}.json'.format(digest))


def salvar_cache_json_sessao(bomba, dados, origem_nome=u'EspecBomba'):
    if not isinstance(dados, dict):
        return
    caminho = _caminho_cache_json_sessao(bomba)
    if caminho:
        try:
            with codecs.open(caminho, 'w', encoding='utf-8') as f:
                json.dump(dados, f, ensure_ascii=False)
        except Exception:
            pass
    try:
        payload = {'origem': to_text(origem_nome or u'EspecBomba'), 'data': dados}
        with codecs.open(_caminho_cache_json_compartilhado(), 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False)
    except Exception:
        pass


def carregar_cache_json_sessao(bomba):
    c_bomba = _caminho_cache_json_sessao(bomba)
    c_shared = _caminho_cache_json_compartilhado()
    candidatos = []
    if c_bomba and os.path.exists(c_bomba):
        candidatos.append((os.path.getmtime(c_bomba), c_bomba))
    if c_shared and os.path.exists(c_shared):
        candidatos.append((os.path.getmtime(c_shared), c_shared))
    candidatos.sort(key=lambda x: x[0], reverse=True)
    for _, cam in candidatos:
        try:
            with codecs.open(cam, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            if isinstance(raw, dict) and 'data' in raw and isinstance(raw.get('data'), dict):
                return raw['data']
            if isinstance(raw, dict):
                return raw
        except Exception:
            continue
    return None


def erro_amigavel(ex):
    """Troca mensagens técnicas da API do Revit por texto claro."""
    bruto = to_text(ex)
    baixo = bruto.lower()
    regras = (
        (u'outside of transaction', u'Falha interna ao gravar (fora de transação). Tente novamente.'),
        (u'read-only', u'O parâmetro é somente leitura e não pode ser alterado.'),
        (u'somente leitura', u'O parâmetro é somente leitura e não pode ser alterado.'),
        (u'not valid', u'O elemento não existe mais ou não é válido. Selecione-o de novo.'),
        (u'has been deleted', u'O elemento foi excluído do projeto.'),
        (u'cannot be modified', u'O Revit não permite alterar este elemento (pode estar em um grupo ou bloqueado).'),
        (u'worksharing', u'O elemento está sendo editado por outra pessoa (compartilhamento de trabalho).'),
        (u'owned by', u'O elemento está sendo editado por outra pessoa (compartilhamento de trabalho).'),
        (u'storage type', u'O valor não combina com o tipo do parâmetro (texto ou número).'),
    )
    for chave, texto in regras:
        if chave in baixo:
            return texto
    return bruto


def transacao(nome):
    t = DB.Transaction(doc, nome)
    avisos = SilenciarAvisos()
    opts = t.GetFailureHandlingOptions()
    opts.SetFailuresPreprocessor(avisos)
    t.SetFailureHandlingOptions(opts)
    return t, avisos


def gravar_marca(el, texto, preferir_tipo, nome):
    """Grava o parâmetro Marca no elemento/tipo."""
    if not texto:
        return []
    p, _ = localizar_marca(el, preferir_tipo)
    if p is None:
        raise Exception(u'O parâmetro "Marca" não foi encontrado em {}.'.format(nome))
    if p.IsReadOnly:
        raise Exception(u'O parâmetro "Marca" em {} é somente leitura.'.format(nome))
    if not p.Set(texto):
        raise Exception(u'O Revit não aceitou o texto da Marca em {}.'.format(nome))
    return []


def gravar_modelo(el, texto, preferir_tipo, nome):
    """Grava o parâmetro Modelo no elemento/tipo."""
    if not texto:
        return []
    p, _ = localizar_modelo(el, True)
    if p is None:
        raise Exception(u'O parâmetro "Modelo" não foi encontrado em {}.'.format(nome))
    if p.IsReadOnly:
        raise Exception(u'O parâmetro "Modelo" em {} é somente leitura.'.format(nome))
    if (p.AsString() or u'') == texto:
        return []
    if not p.Set(texto):
        raise Exception(u'O Revit não aceitou o texto do Modelo em {}.'.format(nome))
    return []


def gravar_descricao(el, texto, preferir_tipo, nome, marca=None, usar_modelo=False):
    """Grava num elemento, em transação própria: a falha de um não desfaz o outro.
    Devolve a lista de avisos do Revit; levanta exceção se não gravou."""
    t, avisos = transacao(u'{} - {}'.format(NOME_FERRAMENTA, nome))
    t.Start()
    try:
        p, _ = localizar_descricao(el, preferir_tipo)
        if p is None:
            criar_parametro_descricao(el)
            doc.Regenerate()
            p, _ = localizar_descricao(el, preferir_tipo)
        if p is None:
            raise Exception(u'O parâmetro "{}" não foi encontrado.'.format(PARAM_DESCRICAO))
        if p.IsReadOnly:
            raise Exception(u'O parâmetro "{}" é somente leitura.'.format(PARAM_DESCRICAO))
        if not p.Set(texto):
            raise Exception(u'O Revit não aceitou o texto.')
        if marca:        # Modelo (bomba) ou Marca (quadro) na mesma transação
            if usar_modelo:
                gravar_modelo(el, marca, preferir_tipo, nome)
            else:
                gravar_marca(el, marca, preferir_tipo, nome)
        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou a gravação.')
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return sorted(set(avisos.avisos))


def gravar_dados(alteracoes):
    """Grava os dados da bomba numa transação só. alteracoes: [(parâmetro, rótulo, texto), ...]"""
    t, avisos = transacao(u'{} - Dados'.format(NOME_FERRAMENTA))
    t.Start()
    try:
        for p, rotulo, texto in alteracoes:
            try:
                escrever_valor(p, texto)
                doc.Regenerate()
            except Exception as ex:
                raise Exception(u'{} (= "{}"): {}'.format(rotulo, texto, ex))
        if t.Commit() != DB.TransactionStatus.Committed:
            campos = u', '.join(u'{}={}'.format(r, v) for _, r, v in alteracoes)
            det = u' | '.join(avisos.avisos) if avisos.avisos else u''
            msg = u'O Revit não confirmou a gravação ({}).'.format(campos)
            if det:
                msg += u' Detalhe: ' + det
            raise Exception(msg)
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return sorted(set(avisos.avisos))


def ponto_elemento(el):
    """Retorna o XYZ de localização do elemento (LocationPoint ou centro da BoundingBox)."""
    if el is None:
        return None
    loc = getattr(el, 'Location', None)
    if loc is not None and hasattr(loc, 'Point'):
        return loc.Point
    try:
        bbox = el.get_BoundingBox(None)
        if bbox is not None:
            return (bbox.Min + bbox.Max) * 0.5
    except Exception:
        pass
    return None


def calcular_distancia_metros(el1, el2):
    """Retorna a distância em metros (planta + |ΔZ| com folga de 5%) entre dois elementos (1 pé = 0.3048 m)."""
    p1 = ponto_elemento(el1)
    p2 = ponto_elemento(el2)
    if p1 is None or p2 is None:
        return None
    dx = p2.X - p1.X
    dy = p2.Y - p1.Y
    dz = p2.Z - p1.Z
    dist_calculada_pes = math.sqrt(dx * dx + dy * dy) + abs(dz)
    return (dist_calculada_pes * 0.3048) * 1.05


# ==========================================================================
# 4A. CABO DIMENSIONADO NOS ELETRODUTOS (JSON PHASE-PUMP)
# ==========================================================================
PARAM_TIPO_CONDUTOR_ELETRODUTO = u'Tipo de Condutor'


class FiltroEletroduto(UI.Selection.ISelectionFilter):
    """Permite selecionar apenas eletrodutos (OST_Conduit) na vista."""

    def AllowElement(self, elem):
        try:
            return (elem is not None and elem.Category is not None
                    and eid_value(elem.Category.Id) == int(DB.BuiltInCategory.OST_Conduit))
        except Exception:
            return False

    def AllowReference(self, reference, position):
        return False


def extrair_cabo_json(dados, carga):
    """Extrai o cabo dimensionado do JSON do Phase-Pump.
    Retorna dict {'secao', 'qtd', 'tipo', 'descricao', 'comprimento_m', 'queda_tensao_pct'} ou None.
    """
    cabo_obj = (
        (carga.get('cabo') if isinstance(carga, dict) else None)
        or (carga.get('caboSubmerso') if isinstance(carga, dict) else None)
        or (dados.get('cabo') if isinstance(dados, dict) else None)
        or {}
    )
    if not isinstance(cabo_obj, dict):
        cabo_obj = {}

    secao_raw = cabo_obj.get('secao_mm2')
    if secao_raw is None and isinstance(carga, dict):
        secao_raw = carga.get('bitolaMm2')
    if secao_raw is None and isinstance(dados, dict):
        secao_raw = dados.get('bitolaMm2')
    if secao_raw is None:
        return None

    try:
        secao = float(to_text(secao_raw).replace(u',', u'.'))
    except Exception:
        return None
    if secao <= 0:
        return None

    qtd = None
    for fonte in (cabo_obj.get('condutores'), cabo_obj.get('descricao')):
        m = re.search(r'(\d+)', to_text(fonte))
        if m:
            try:
                qtd = int(m.group(1))
                break
            except Exception:
                pass
    if qtd is None and isinstance(carga, dict):
        fases = carga.get('fases')
        if fases in (3, '3'):
            qtd = 3
        elif fases in (1, '1'):
            qtd = 2
    if qtd is None or qtd <= 0:
        return None

    tipo = to_text(cabo_obj.get('tipo') or u'').strip()
    desc = to_text(cabo_obj.get('descricao') or u'').strip()
    if not desc:
        sec_txt = u'{:.1f}'.format(secao).replace(u'.', u',')
        desc = u'{}x {} mm²'.format(qtd, sec_txt)

    return {
        'secao': secao,
        'qtd': qtd,
        'tipo': tipo,
        'descricao': desc,
        'comprimento_m': cabo_obj.get('comprimento_m'),
        'queda_tensao_pct': cabo_obj.get('queda_tensao_pct'),
    }


def _nomes_param_secao_fase_a(secao):
    """Candidatos de nome do parâmetro no eletroduto, ex.: '4,0mm²_Fase A'."""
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


def _localizar_param_eletroduto(el, nomes):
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
    """Retorna os conectores de um eletroduto (MEPCurve) ou conexão (FamilyInstance)."""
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
    """A partir dos eletrodutos selecionados, percorre conexões (OST_ConduitFitting)
    e retorna todos os eletrodutos (OST_Conduit) conectados em sequência."""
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


def _ler_qtd_parametro(p):
    """Lê valor numérico (>= 0) de um parâmetro de quantidade de cabos, ou None."""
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


def _eh_param_bitola_fase_a(nome):
    n = to_text(nome).strip()
    return n.endswith(u'mm²_Fase A') or n.endswith(u'mm2_Fase A')


def _parametros_outras_bitolas(el, cands_atual):
    """Retorna [(param, valor)] de outros parâmetros '*mm²_Fase A' com valor > 0."""
    atual_set = set(cands_atual)
    encontrados = []
    for p in el.Parameters:
        try:
            nome = to_text(p.Definition.Name)
            if not _eh_param_bitola_fase_a(nome) or nome in atual_set:
                continue
            val = _ler_qtd_parametro(p)
            if val is not None and val > 0:
                encontrados.append((p, val))
        except Exception:
            continue
    return encontrados


def detectar_outras_bitolas_eletrodutos(eletrodutos, secao_atual):
    """Retorna lista ordenada [(nome_param, qtd_eletrodutos, soma_cabos)] de outras bitolas > 0."""
    cands_atual = _nomes_param_secao_fase_a(secao_atual)
    resumo = {}
    for el in eletrodutos:
        for p, val in _parametros_outras_bitolas(el, cands_atual):
            nome = to_text(p.Definition.Name)
            qtd_el, total_cabos = resumo.get(nome, (0, 0.0))
            resumo[nome] = (qtd_el + 1, total_cabos + val)
    return sorted([(nome, qtd_el, tot) for nome, (qtd_el, tot) in resumo.items()],
                  key=lambda item: natural_key(item[0]))


DIAMETRO_EXT_CABO_MM = {
    1.5: 6.0,
    2.5: 6.4,
    4.0: 6.9,
    6.0: 7.4,
    10.0: 8.3,
    16.0: 9.3,
    25.0: 11.0,
    35.0: 12.1,
    50.0: 13.8,
    70.0: 15.5,
    95.0: 17.8,
    120.0: 19.4,
    150.0: 21.5,
    185.0: 23.8,
    240.0: 26.8,
}
DIAMETROS_COMERCIAIS_MM = [16, 20, 25, 32, 40, 50, 63, 75, 90, 110]


def _diametro_ext_cabo_mm(secao_mm2):
    s = float(secao_mm2)
    if s in DIAMETRO_EXT_CABO_MM:
        return DIAMETRO_EXT_CABO_MM[s]
    return max(4.5, math.sqrt(s / 0.7854) + 4.2)


def _diametro_interno_eletroduto_mm(el):
    """Lê o diâmetro interno (ou nominal) do eletroduto em mm."""
    for bip in (DB.BuiltInParameter.RBS_CONDUIT_INNER_DIAM_PARAM,
                DB.BuiltInParameter.RBS_CONDUIT_DIAMETER_PARAM):
        try:
            p = el.get_Parameter(bip)
            if p is not None and p.HasValue:
                mm = DB.UnitUtils.ConvertFromInternalUnits(p.AsDouble(), DB.UnitTypeId.Millimeters)
                if mm > 0:
                    return mm
        except Exception:
            continue
    return None


def _extrair_secao_param_mm2(nome_param):
    m = re.match(r'^\s*(\d+(?:[.,]\d+)?)\s*mm[²2]_', to_text(nome_param))
    if not m:
        return None
    try:
        return float(m.group(1).replace(u',', u'.'))
    except Exception:
        return None


def verificar_diametro_eletrodutos(eletrodutos, cabo_info, limpar_outras=False):
    """Verifica a taxa de ocupação pela NBR 5410 (53% 1 cabo, 31% 2 cabos, 40% >=3 cabos).
    Retorna (inadequados, max_ocup_pct, limite_pct).
    inadequados: [(el, d_int_mm, ocup_pct, lim_pct, d_rec_mm)]
    """
    cands_atual = set(_nomes_param_secao_fase_a(cabo_info['secao']))
    d_ext_novo = _diametro_ext_cabo_mm(cabo_info['secao'])
    area_novo_unit = math.pi * (d_ext_novo / 2.0) ** 2

    inadequados = []
    max_ocup = 0.0
    lim_ref = 40.0

    for el in eletrodutos:
        d_int = _diametro_interno_eletroduto_mm(el)
        if d_int is None or d_int <= 0:
            continue
        area_duto = math.pi * (d_int / 2.0) ** 2

        total_qtd = int(cabo_info['qtd'])
        area_cabos = total_qtd * area_novo_unit

        if not limpar_outras:
            for p in el.Parameters:
                try:
                    nome = to_text(p.Definition.Name)
                    if nome in cands_atual:
                        continue
                    sec = _extrair_secao_param_mm2(nome)
                    if sec is None:
                        continue
                    qtd_ex = _ler_qtd_parametro(p)
                    if qtd_ex is not None and qtd_ex > 0:
                        d_ex = _diametro_ext_cabo_mm(sec)
                        total_qtd += int(round(qtd_ex))
                        area_cabos += qtd_ex * (math.pi * (d_ex / 2.0) ** 2)
                except Exception:
                    continue

        if total_qtd <= 1:
            limite = 0.53
        elif total_qtd == 2:
            limite = 0.31
        else:
            limite = 0.40

        ocup = area_cabos / area_duto
        ocup_pct = ocup * 100.0
        lim_pct = limite * 100.0
        if ocup_pct > max_ocup:
            max_ocup = ocup_pct
            lim_ref = lim_pct

        if ocup > limite:
            d_min_mm = 2.0 * math.sqrt((area_cabos / limite) / math.pi)
            d_rec = next((dc for dc in DIAMETROS_COMERCIAIS_MM if dc >= d_min_mm), int(math.ceil(d_min_mm)))
            inadequados.append((el, d_int, ocup_pct, lim_pct, d_rec))

    return inadequados, max_ocup, lim_ref


def gravar_cabo_eletrodutos(eletrodutos, cabo_info, limpar_outras=False):
    """Grava a quantidade de cabos em Xmm²_Fase A e o tipo em 'Tipo de Condutor' nos eletrodutos."""
    cands_sec = _nomes_param_secao_fase_a(cabo_info['secao'])
    qtd = int(cabo_info['qtd'])
    tipo_txt = to_text(cabo_info.get('tipo') or u'').strip()

    t, avisos = transacao(u'{} - Cabo no Eletroduto'.format(NOME_FERRAMENTA))
    t.Start()
    atualizados = 0
    zerados = 0
    problemas = []
    try:
        for el in eletrodutos:
            p_sec = _localizar_param_eletroduto(el, cands_sec)
            if p_sec is None:
                problemas.append((
                    el, u'Parâmetro "{}" não encontrado no eletroduto.'.format(cands_sec[0])))
                continue
            if p_sec.IsReadOnly:
                problemas.append((
                    el, u'Parâmetro "{}" é somente leitura.'.format(p_sec.Definition.Name)))
                continue

            try:
                if p_sec.StorageType == DB.StorageType.Integer:
                    ok = p_sec.Set(qtd)
                elif p_sec.StorageType == DB.StorageType.Double:
                    ok = p_sec.Set(float(qtd))
                else:
                    ok = p_sec.Set(to_text(qtd))
                if not ok:
                    problemas.append((
                        el, u'O Revit não aceitou o valor {} em "{}".'.format(qtd, p_sec.Definition.Name)))
                    continue
            except Exception as ex:
                problemas.append((
                    el, u'Erro ao gravar "{}": {}'.format(p_sec.Definition.Name, erro_amigavel(ex))))
                continue

            if limpar_outras:
                for p_outro, _ in _parametros_outras_bitolas(el, cands_sec):
                    if p_outro.IsReadOnly:
                        continue
                    try:
                        if p_outro.StorageType == DB.StorageType.Integer:
                            if p_outro.Set(0):
                                zerados += 1
                        elif p_outro.StorageType == DB.StorageType.Double:
                            if p_outro.Set(0.0):
                                zerados += 1
                        else:
                            if p_outro.Set(u'0'):
                                zerados += 1
                    except Exception:
                        pass

            if tipo_txt:
                p_tipo = _localizar_param_eletroduto(el, [PARAM_TIPO_CONDUTOR_ELETRODUTO])
                if p_tipo is None:
                    problemas.append((
                        el, u'Quantidade gravada, mas "{}" não foi encontrado.'.format(
                            PARAM_TIPO_CONDUTOR_ELETRODUTO)))
                    atualizados += 1
                    continue
                if p_tipo.IsReadOnly:
                    problemas.append((
                        el, u'Quantidade gravada, mas "{}" é somente leitura.'.format(
                            PARAM_TIPO_CONDUTOR_ELETRODUTO)))
                    atualizados += 1
                    continue
                if not p_tipo.Set(tipo_txt):
                    problemas.append((
                        el, u'Quantidade gravada, mas o Revit não aceitou "{}" em "{}".'.format(
                            tipo_txt, PARAM_TIPO_CONDUTOR_ELETRODUTO)))
                    atualizados += 1
                    continue

            atualizados += 1

        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou a gravação nos eletrodutos.')
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return atualizados, zerados, problemas, sorted(set(avisos.avisos))


# ==========================================================================
# 4B. CABOS DOS ELETRODOS DE NÍVEL (POÇO -> QCB)
# ==========================================================================
def metros_para_interno(metros):
    """Converte metros para unidades internas do Revit (pés)."""
    return DB.UnitUtils.ConvertToInternalUnits(float(metros), DB.UnitTypeId.Meters)


def interno_para_metros(valor_interno):
    """Converte unidades internas do Revit (pés) para metros."""
    return DB.UnitUtils.ConvertFromInternalUnits(float(valor_interno), DB.UnitTypeId.Meters)


def ponto_conector_eletrico(el):
    """Retorna o XYZ do primeiro conector elétrico válido do elemento, ou None."""
    if el is None:
        return None
    mep = getattr(el, 'MEPModel', None)
    if mep is None:
        return None
    cm = getattr(mep, 'ConnectorManager', None)
    if cm is None:
        return None
    conns = getattr(cm, 'Connectors', None)
    if conns is None:
        return None
    for conn in conns:
        try:
            if conn.Domain == DB.Domain.DomainElectrical and conn.Origin is not None:
                return conn.Origin
        except Exception:
            continue
    return None


def ponto_insercao_familia(el):
    """Retorna o XYZ do ponto de inserção da família (LocationPoint), ou None."""
    if el is None:
        return None
    loc = getattr(el, 'Location', None)
    if loc is not None and hasattr(loc, 'Point') and loc.Point is not None:
        return loc.Point
    return None


def localizar_ponto_eletrodo(el):
    """Retorna (XYZ, 'conector' | 'insercao') ou (None, None)."""
    pt_conn = ponto_conector_eletrico(el)
    if pt_conn is not None:
        return pt_conn, 'conector'
    pt_ins = ponto_insercao_familia(el)
    if pt_ins is not None:
        return pt_ins, 'insercao'
    return None, None


def calcular_distancia_horizontal_qcb_poco(bomba, quadro):
    """Calcula DH em metros usando apenas X e Y (conectores elétricos; fallback ponto de inserção).
    Retorna (dh_metros, metodo_texto, por_aproximacao, erro_msg).
    """
    if bomba is None:
        return None, None, False, u'Nenhuma bomba selecionada para localização.'
    if quadro is None:
        return None, None, False, u'Nenhum quadro elétrico (QCB) selecionado para localização.'

    p_bomba, orig_bomba = localizar_ponto_eletrodo(bomba)
    if p_bomba is None:
        return None, None, False, u'A bomba "{}" não possui conector elétrico nem ponto de inserção válido.'.format(
            nome_elemento(bomba))

    p_qcb, orig_qcb = localizar_ponto_eletrodo(quadro)
    if p_qcb is None:
        return None, None, False, u'O quadro elétrico "{}" não possui conector elétrico nem ponto de inserção válido.'.format(
            nome_elemento(quadro))

    dx_int = p_bomba.X - p_qcb.X
    dy_int = p_bomba.Y - p_qcb.Y
    dh_int = math.sqrt(dx_int * dx_int + dy_int * dy_int)
    dh_m = interno_para_metros(dh_int)

    por_aproximacao = not (orig_bomba == 'conector' and orig_qcb == 'conector')
    metodo = u'Pontos de inserção' if por_aproximacao else u'Conectores'
    return dh_m, metodo, por_aproximacao, None


def ler_profundidade_bomba_metros(bomba):
    """Lê a profundidade da bomba (em metros) se houver parâmetro compatível (> 0), ou None."""
    if bomba is None:
        return None
    tipo = doc.GetElement(bomba.GetTypeId())
    p, _ = localizar_dado(bomba, tipo, PARAMETROS_PROFUNDIDADE_BOMBA)
    if p is not None and p.HasValue:
        try:
            if p.StorageType == DB.StorageType.Double:
                try:
                    if p.Definition.GetDataType() == DB.SpecTypeId.Length:
                        val = interno_para_metros(p.AsDouble())
                    else:
                        val = float(p.AsDouble())
                except Exception:
                    val = interno_para_metros(p.AsDouble())
                return val if val > 0 else None
            if p.StorageType == DB.StorageType.Integer:
                val = float(p.AsInteger())
                return val if val > 0 else None
            if p.StorageType == DB.StorageType.String:
                val = valor_numero(p.AsString())
                return val if (val is not None and val > 0) else None
        except Exception:
            return None

    for bip in (DB.BuiltInParameter.INSTANCE_ELEVATION_PARAM,
                DB.BuiltInParameter.INSTANCE_FREE_HOST_OFFSET_PARAM):
        try:
            p_el = bomba.get_Parameter(bip)
            if p_el is not None and p_el.HasValue:
                elev_m = interno_para_metros(p_el.AsDouble())
                if elev_m < -1e-6:
                    return abs(elev_m)
        except Exception:
            continue
    return None


def calcular_cabos_eletrodos(pne_texto, pnd_texto, dh_m, pbomba_m=None):
    """Valida PNE, PND e Pbomba e calcula os comprimentos individuais (folga 5%) e total.
    Retorna (resultado_dict, erro_msg).
    """
    t_pne = to_text(pne_texto).strip()
    t_pnd = to_text(pnd_texto).strip()
    if not t_pne:
        return None, u'Informe a profundidade do Nível Estático (m).'
    if not t_pnd:
        return None, u'Informe a profundidade do Nível Dinâmico (m).'

    pne = valor_numero(t_pne)
    if pne is None:
        return None, u'Nível Estático inválido: digite um número positivo em metros (ex.: 15,5).'
    pnd = valor_numero(t_pnd)
    if pnd is None:
        return None, u'Nível Dinâmico inválido: digite um número positivo em metros (ex.: 30).'

    if pne <= 0:
        return None, u'O Nível Estático deve ser maior que zero (medido a partir da boca do poço).'
    if pnd <= 0:
        return None, u'O Nível Dinâmico deve ser maior que zero (medido a partir da boca do poço).'
    if pne >= pnd:
        return None, u'O Nível Estático deve ser menor que o Nível Dinâmico.'

    p_ref = pnd + 10.0
    if pbomba_m is not None and p_ref > (pbomba_m + 1e-6):
        msg = (u'Aviso: o eletrodo de referência ({:.2f} m) ficaria abaixo da bomba ({:.2f} m). '
               u'Revise os níveis Estático e Dinâmico.').format(p_ref, pbomba_m).replace(u'.', u',')
        return None, msg

    l_ne = (dh_m + pne) * 1.05
    l_nd = (dh_m + pnd) * 1.05
    l_ref = (dh_m + p_ref) * 1.05
    l_total = l_ne + l_nd + l_ref

    return {
        'pne': pne,
        'pnd': pnd,
        'pref': p_ref,
        'dh': dh_m,
        'l_ne': l_ne,
        'l_nd': l_nd,
        'l_ref': l_ref,
        'l_total': l_total,
        'secao': SECAO_CABO_ELETRODOS,
        'tipo': TIPO_CABO_ELETRODOS,
    }, None


def identificacao_bomba_para_qcb(bomba):
    """Identificação legível da bomba/poço para gravação no QCB."""
    if bomba is None:
        return u''
    p_marca, _ = localizar_marca(bomba, True)
    marca = to_text(p_marca.AsString()).strip() if p_marca is not None else u''
    nome = nome_elemento(bomba)
    if marca:
        return u'{} ({})'.format(marca, nome)
    return nome


def grupo_ui_eletrodos():
    """Retorna GroupTypeId compatível com Revit 2026 (seção Dados na paleta de Propriedades)."""
    for nome in ('Data', 'IdentityData', 'General'):
        g = getattr(DB.GroupTypeId, nome, None)
        if g is not None:
            return g
    return DB.GroupTypeId.IdentityData


def _spec_type_eletrodo(tipo):
    if tipo == 'length':
        return DB.SpecTypeId.Length
    return DB.SpecTypeId.String.Text


def garantir_parametros_eletrodos():
    """Cria e vincula (instância) os parâmetros compartilhados dos eletrodos à categoria
    Equipamentos elétricos caso não existam. Chamar com transação aberta.
    Retorna a lista dos nomes criados/vinculados.
    """
    cat_equip = DB.Category.GetCategory(doc, DB.BuiltInCategory.OST_ElectricalEquipment)
    if cat_equip is None:
        raise Exception(u'A categoria Equipamentos elétricos não está disponível no projeto.')

    vinculos = doc.ParameterBindings
    existentes = {}
    it = vinculos.ForwardIterator()
    it.Reset()
    while it.MoveNext():
        defn = it.Key
        binding = it.Current
        if defn is not None:
            existentes[defn.Name] = (defn, binding)

    faltantes = []
    for nome, tipo in PARAMETROS_ELETRODOS_QCB:
        if nome in existentes:
            _, binding = existentes[nome]
            cats = getattr(binding, 'Categories', None)
            if isinstance(binding, DB.InstanceBinding) and cats is not None and cats.Contains(cat_equip):
                continue
        faltantes.append((nome, tipo))

    if not faltantes:
        return []

    app = doc.Application
    try:
        original_spf = app.SharedParametersFilename
    except Exception:
        original_spf = u''
    temp_spf = None
    criados = []
    grupo_ui = grupo_ui_eletrodos()

    def _garantir_arquivo_sp_temporario():
        caminho = os.path.join(tempfile.gettempdir(), 'phase_eletrodos_sp.txt')
        precisa_gravar = not os.path.exists(caminho)
        if not precisa_gravar:
            try:
                with open(caminho, 'rb') as f:
                    raw = f.read()
                precisa_gravar = (b'*META' not in raw and b'*\x00M\x00E\x00T\x00A' not in raw)
            except Exception:
                precisa_gravar = True
        if precisa_gravar:
            cabecalho = (
                '# This is a Revit shared parameter file.\n'
                '# Do not edit manually.\n'
                '*META\tVERSION\tMINVERSION\n'
                'META\t2\t1\n'
                '*GROUP\tID\tNAME\n'
                '*PARAM\tGUID\tNAME\tDATATYPE\tDATACATEGORY\tGROUP\tVISIBLE\tDESCRIPTION\tUSERMODIFIABLE\tHIDEWHENNOVALUE\n'
            )
            with open(caminho, 'w') as f:
                f.write(cabecalho)
        return caminho

    def _abrir_def_file():
        def_f = app.OpenSharedParameterFile()
        if def_f is None:
            raise Exception(u'Não foi possível abrir o arquivo de parâmetros compartilhados.')
        return def_f

    def _obter_ou_criar_definicao(df, nome, tipo):
        grupo = None
        for g in df.Groups:
            if g.Name == GRUPO_COMPARTILHADO:
                grupo = g
                break
        if grupo is None:
            grupo = df.Groups.Create(GRUPO_COMPARTILHADO)
        defn = None
        for d in grupo.Definitions:
            if d.Name == nome:
                defn = d
                break
        if defn is None:
            opts = DB.ExternalDefinitionCreationOptions(nome, _spec_type_eletrodo(tipo))
            defn = grupo.Definitions.Create(opts)
        return defn

    try:
        def_file = None
        if original_spf and os.path.exists(original_spf):
            try:
                def_file = _abrir_def_file()
            except Exception:
                def_file = None

        if def_file is None:
            temp_spf = _garantir_arquivo_sp_temporario()
            app.SharedParametersFilename = temp_spf
            def_file = _abrir_def_file()

        for nome, tipo in faltantes:
            if nome in existentes:
                defn, binding = existentes[nome]
                categorias = app.Create.NewCategorySet()
                categorias.Insert(cat_equip)
                if hasattr(binding, 'Categories'):
                    for c in binding.Categories:
                        if not categorias.Contains(c):
                            categorias.Insert(c)
                ok = vinculos.ReInsert(defn, app.Create.NewInstanceBinding(categorias), grupo_ui)
            else:
                try:
                    defn = _obter_ou_criar_definicao(def_file, nome, tipo)
                except Exception:
                    # Caso o arquivo original do usuário seja somente leitura, usa arquivo temporário
                    if temp_spf is None:
                        temp_spf = _garantir_arquivo_sp_temporario()
                        app.SharedParametersFilename = temp_spf
                        def_file = _abrir_def_file()
                    defn = _obter_ou_criar_definicao(def_file, nome, tipo)

                categorias = app.Create.NewCategorySet()
                categorias.Insert(cat_equip)
                ok = vinculos.Insert(defn, app.Create.NewInstanceBinding(categorias), grupo_ui)

            if not ok:
                raise Exception(u'O Revit não aceitou criar/vincular o parâmetro "{}".'.format(nome))
            criados.append(nome)
    finally:
        if temp_spf is not None:
            try:
                app.SharedParametersFilename = original_spf or u''
            except Exception:
                pass

    return criados


def _gravar_parametro_instancia(el, nome, valor, eh_comprimento):
    p = el.LookupParameter(nome)
    if p is None:
        raise Exception(u'O parâmetro "{}" não foi encontrado no quadro elétrico.'.format(nome))
    if p.IsReadOnly:
        raise Exception(u'O parâmetro "{}" no quadro elétrico é somente leitura.'.format(nome))
    if eh_comprimento:
        ok = p.Set(metros_para_interno(valor))
    else:
        ok = p.Set(to_text(valor))
    if not ok:
        raise Exception(u'O Revit não aceitou gravar "{}" no parâmetro "{}".'.format(valor, nome))


def gravar_eletrodos_qcb(quadro, bomba, resultado, dh_m, metodo_loc):
    """Cria os parâmetros no QCB se faltarem e grava comprimentos, especificação e conferência."""
    t, avisos = transacao(u'{} - Cabos Eletrodos'.format(NOME_FERRAMENTA))
    t.Start()
    try:
        criados = garantir_parametros_eletrodos()
        if criados:
            doc.Regenerate()

        valores = [
            (PARAM_CABO_NE, resultado['l_ne'], True),
            (PARAM_CABO_ND, resultado['l_nd'], True),
            (PARAM_CABO_REF, resultado['l_ref'], True),
            (PARAM_CABO_TOTAL, resultado['l_total'], True),
            (PARAM_SECAO_CABO, resultado['secao'], False),
            (PARAM_TIPO_CABO, resultado['tipo'], False),
            (PARAM_PROF_NE, resultado['pne'], True),
            (PARAM_PROF_ND, resultado['pnd'], True),
            (PARAM_PROF_REF, resultado['pref'], True),
            (PARAM_DIST_H_POCO, dh_m, True),
            (PARAM_METODO_LOC, metodo_loc, False),
            (PARAM_BOMBA_ASSOC, identificacao_bomba_para_qcb(bomba), False),
        ]
        for nome, val, eh_comp in valores:
            _gravar_parametro_instancia(quadro, nome, val, eh_comp)

        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou a gravação dos cabos dos eletrodos.')
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return criados, sorted(set(avisos.avisos))


def zerar_eletrodos_qcb(quadro):
    """Zera os parâmetros de cabos dos eletrodos já gravados no QCB."""
    t, avisos = transacao(u'{} - Zerar Eletrodos'.format(NOME_FERRAMENTA))
    t.Start()
    try:
        numericos = (
            PARAM_CABO_NE, PARAM_CABO_ND, PARAM_CABO_REF, PARAM_CABO_TOTAL,
            PARAM_PROF_NE, PARAM_PROF_ND, PARAM_PROF_REF, PARAM_DIST_H_POCO,
        )
        textos = (PARAM_SECAO_CABO, PARAM_TIPO_CABO, PARAM_METODO_LOC, PARAM_BOMBA_ASSOC)
        for nome in numericos:
            p = quadro.LookupParameter(nome)
            if p is not None and not p.IsReadOnly:
                p.Set(0.0)
        for nome in textos:
            p = quadro.LookupParameter(nome)
            if p is not None and not p.IsReadOnly:
                p.Set(u'')
        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou a limpeza dos cabos dos eletrodos.')
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return sorted(set(avisos.avisos))


NOME_FAMILIA_SENSOR = u'Sensor_Poço'
RFA_SENSOR_POCO = os.path.join(os.path.dirname(__file__), u'Sensor_Poço.rfa')
NOME_FAMILIA_QUADRO_SOBREPOR = u'Quadro Metálico Sobrepor'
RFA_QUADRO_SOBREPOR = os.path.join(os.path.dirname(__file__), u'Quadro Metálico Sobrepor.rfa')
ETAPAS_SENSORES = (u'NE', u'ND', u'REF')


def extrair_quadros_json(dados):
    """Extrai dimensões e especificações de quadros metálicos (Drive Solar e/ou QPBB) do JSON."""
    if not isinstance(dados, dict):
        return []
    itens = []
    inv = dados.get('inversor') or {}
    qm = inv.get('quadroMetalico')
    if isinstance(qm, dict) and qm.get('necessitaQuadro', True) is not False:
        try:
            h_mm = int(round(float(qm.get('alturaMm') or (float(qm.get('alturaCm') or 0) * 10))))
            l_mm = int(round(float(qm.get('larguraMm') or (float(qm.get('larguraCm') or 0) * 10))))
            p_mm = int(round(float(qm.get('profundidadeMm') or (float(qm.get('profundidadeCm') or 0) * 10))))
        except Exception:
            h_mm = l_mm = p_mm = 0
        if h_mm > 0 and l_mm > 0 and p_mm > 0:
            lbl = to_text(qm.get('label') or u'{} × {} × {} cm'.format(h_mm // 10, l_mm // 10, p_mm // 10))
            itens.append({
                'tipo': 'drive',
                'titulo': u'Quadro do Inversor (Drive): {}'.format(lbl),
                'nome_painel': u'QCB - Inversor Solar',
                'altura_mm': h_mm,
                'largura_mm': l_mm,
                'profundidade_mm': p_mm,
                'modelo': u'Quadro Metálico (Inversor Solar)',
                'descricao': (
                    u'Quadro de Comando para Inversor Solar, metálico, de sobrepor, '
                    u'dimensões mínimas de {} × {} × {} mm, grau de proteção IP54 ou superior, '
                    u'completo com placa de montagem'
                ).format(h_mm, l_mm, p_mm),
            })

    cp = dados.get('cabosEProtecoes') or {}
    cbat = cp.get('circuitoBaterias') or {}
    qpbb = cbat.get('qpbb')
    if isinstance(qpbb, dict):
        try:
            h_mm = int(round(float(qpbb.get('alturaMm') or (float(qpbb.get('alturaCm') or 0) * 10))))
            l_mm = int(round(float(qpbb.get('larguraMm') or (float(qpbb.get('larguraCm') or 0) * 10))))
            p_mm = int(round(float(qpbb.get('profundidadeMm') or (float(qpbb.get('profundidadeCm') or 0) * 10))))
        except Exception:
            h_mm = l_mm = p_mm = 0
        if h_mm > 0 and l_mm > 0 and p_mm > 0:
            lbl = to_text(qpbb.get('label') or u'{} × {} × {} cm'.format(h_mm // 10, l_mm // 10, p_mm // 10))
            itens.append({
                'tipo': 'qpbb',
                'titulo': u'QPBB (Baterias): {}'.format(lbl),
                'nome_painel': u'QPBB - Baterias',
                'altura_mm': h_mm,
                'largura_mm': l_mm,
                'profundidade_mm': p_mm,
                'modelo': u'QPBB - Quadro de Proteção CC',
                'descricao': (
                    u'Quadro de Proteção de Banco de Baterias (QPBB), metálico, de sobrepor, '
                    u'dimensões mínimas de {} × {} × {} mm, placa de montagem, grau de proteção IP54 ou superior'
                ).format(h_mm, l_mm, p_mm),
            })
    return itens


def _obter_familia_quadro_sobrepor():
    """Localiza a família Quadro Metálico Sobrepor no projeto ou carrega do .rfa da extensão."""
    fam = None
    alvo_low = NOME_FAMILIA_QUADRO_SOBREPOR.lower()
    for f in DB.FilteredElementCollector(doc).OfClass(DB.Family):
        if to_text(f.Name).strip().lower() == alvo_low:
            fam = f
            break
    if fam is None:
        if not os.path.exists(RFA_QUADRO_SOBREPOR):
            raise Exception(u'Arquivo da família não encontrado: {}'.format(RFA_QUADRO_SOBREPOR))
        ref_fam = clr.Reference[DB.Family]()
        if not doc.LoadFamily(RFA_QUADRO_SOBREPOR, ref_fam):
            raise Exception(u'Não foi possível carregar a família {}.'.format(NOME_FAMILIA_QUADRO_SOBREPOR))
        fam = ref_fam.Value
    return fam


def _buscar_param_dim(holder, nome_upper):
    if holder is None:
        return None
    p = holder.LookupParameter(nome_upper)
    if p is not None:
        return p
    for cand in holder.Parameters:
        try:
            if to_text(cand.Definition.Name).strip().upper() == nome_upper:
                return cand
        except Exception:
            continue
    return None


def _definir_dims_em_holder(holder, dims_mm):
    """Tenta gravar ALTURA, LARGURA e PROFUNDIDADE no holder (instância ou tipo). Retorna faltantes."""
    faltantes = []
    for nome_p, val_mm in dims_mm:
        p = _buscar_param_dim(holder, nome_p)
        if p is not None and not p.IsReadOnly and p.StorageType == DB.StorageType.Double:
            p.Set(float(val_mm) / 304.8)
        else:
            faltantes.append((nome_p, val_mm))
    return faltantes


def _obter_ou_criar_simbolo_quadro(fam, h_mm, l_mm, p_mm):
    """Retorna um FamilySymbol da família com o tamanho solicitado (criando tipo se necessário)."""
    simbolos_ids = list(fam.GetFamilySymbolIds()) if fam is not None else []
    if not simbolos_ids:
        raise Exception(u'A família {} não possui tipos disponíveis.'.format(NOME_FAMILIA_QUADRO_SOBREPOR))

    nome_tipo_alvo = u'{}x{}x{}mm'.format(int(h_mm), int(l_mm), int(p_mm))
    sym_existente = None
    sym_base = doc.GetElement(simbolos_ids[0])
    for sid in simbolos_ids:
        s = doc.GetElement(sid)
        try:
            sn = to_text(s.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM).AsString() or s.Name).strip()
        except Exception:
            sn = u''
        if sn.lower() == nome_tipo_alvo.lower():
            sym_existente = s
            break

    dims = ((u'ALTURA', h_mm), (u'LARGURA', l_mm), (u'PROFUNDIDADE', p_mm))
    # Verifica se os parâmetros de dimensão estão no Tipo
    tem_dim_no_tipo = any(
        (_buscar_param_dim(sym_base, n) is not None and not _buscar_param_dim(sym_base, n).IsReadOnly)
        for n, _ in dims
    )

    if sym_existente is not None:
        sym = sym_existente
    elif tem_dim_no_tipo:
        sym = sym_base.Duplicate(nome_tipo_alvo)
    else:
        sym = sym_base

    if tem_dim_no_tipo:
        _definir_dims_em_holder(sym, dims)

    if not sym.IsActive:
        sym.Activate()
        doc.Regenerate()
    return sym


def ajustar_dimensoes_quadro(quadro, h_mm, l_mm, p_mm, descricao=None, modelo=None):
    """Ajusta ALTURA, LARGURA e PROFUNDIDADE (mm) de um quadro já existente no modelo (e opcionalmente descrição/modelo)."""
    if quadro is None:
        raise Exception(u'Nenhum quadro selecionado.')
    dims = ((u'ALTURA', h_mm), (u'LARGURA', l_mm), (u'PROFUNDIDADE', p_mm))
    t, avisos = transacao(u'{} - Ajustar Dimensões do Quadro'.format(NOME_FERRAMENTA))
    t.Start()
    try:
        faltantes = _definir_dims_em_holder(quadro, dims)
        if faltantes:
            tipo_atual = doc.GetElement(quadro.GetTypeId())
            fam = tipo_atual.Family if isinstance(tipo_atual, DB.FamilySymbol) else None
            if fam is not None:
                sym_alvo = _obter_ou_criar_simbolo_quadro(fam, h_mm, l_mm, p_mm)
                if sym_alvo is not None and sym_alvo.Id != quadro.GetTypeId():
                    quadro.ChangeTypeId(sym_alvo.Id)
                _definir_dims_em_holder(sym_alvo, faltantes)
        if descricao:
            p_desc, _ = localizar_descricao(quadro, False)
            if p_desc is None:
                criar_parametro_descricao(quadro)
                doc.Regenerate()
                p_desc, _ = localizar_descricao(quadro, False)
            if p_desc is not None and not p_desc.IsReadOnly:
                p_desc.Set(descricao)
        if modelo:
            gravar_modelo(quadro, modelo, False, u'QPBB')
        doc.Regenerate()
        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou o ajuste de dimensões do quadro.')
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return sorted(set(avisos.avisos))


def _tag_sensor_bomba(etapa, bomba):
    return u'Sensor {} [Bomba {}]'.format(etapa, bomba.Id)


def sensores_faltantes(bomba):
    """Retorna as etapas ('NE', 'ND', 'REF') ainda não lançadas para esta bomba."""
    if bomba is None:
        return list(ETAPAS_SENSORES)
    tags_esperadas = dict((_tag_sensor_bomba(etapa, bomba), etapa) for etapa in ETAPAS_SENSORES)
    encontradas = set()
    instancias = (DB.FilteredElementCollector(doc)
                  .OfClass(DB.FamilyInstance)
                  .WhereElementIsNotElementType())
    for inst in instancias:
        try:
            p_com = inst.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
            txt = to_text(p_com.AsString()).strip() if p_com and p_com.HasValue else u''
            if txt in tags_esperadas:
                encontradas.add(tags_esperadas[txt])
        except Exception:
            pass
    return [etapa for etapa in ETAPAS_SENSORES if etapa not in encontradas]


def _nivel_zero_projeto(bomba):
    """Retorna o nível de elevação 0.00 do projeto, ou fallback para nível da bomba / mais baixo."""
    niveis = list(DB.FilteredElementCollector(doc).OfClass(DB.Level))
    if not niveis:
        return None
    niveis.sort(key=lambda lv: lv.Elevation)
    for lv in niveis:
        if abs(lv.Elevation) < 1e-4:
            return lv
    if bomba is not None and getattr(bomba, 'LevelId', None) is not None:
        lv_bomba = doc.GetElement(bomba.LevelId)
        if isinstance(lv_bomba, DB.Level):
            return lv_bomba
    return niveis[0]


def _obter_simbolo_sensor():
    """Localiza a família Sensor_Poço no projeto ou carrega do .rfa da extensão."""
    fam = None
    for f in DB.FilteredElementCollector(doc).OfClass(DB.Family):
        if to_text(f.Name).strip() == NOME_FAMILIA_SENSOR:
            fam = f
            break
    if fam is None:
        if not os.path.exists(RFA_SENSOR_POCO):
            raise Exception(u'Arquivo da família não encontrado: {}'.format(RFA_SENSOR_POCO))
        ref_fam = clr.Reference[DB.Family]()
        if not doc.LoadFamily(RFA_SENSOR_POCO, ref_fam):
            raise Exception(u'Não foi possível carregar a família {}.'.format(NOME_FAMILIA_SENSOR))
        fam = ref_fam.Value
    simbolos_ids = list(fam.GetFamilySymbolIds()) if fam is not None else []
    if not simbolos_ids:
        raise Exception(u'A família {} não possui tipos disponíveis.'.format(NOME_FAMILIA_SENSOR))
    sym = doc.GetElement(simbolos_ids[0])
    if sym is not None and not sym.IsActive:
        sym.Activate()
        doc.Regenerate()
    return sym


def garantir_sensores_nivel(bomba):
    """Lança os 3 sensores de nível (NE, ND, REF) ao lado da bomba no nível 0, se faltarem."""
    faltantes = sensores_faltantes(bomba)
    if not faltantes:
        return 0, []
    p_bomba = ponto_elemento(bomba)
    if p_bomba is None:
        raise Exception(u'Não foi possível obter a localização da bomba para lançar os sensores.')
    nivel = _nivel_zero_projeto(bomba)
    if nivel is None:
        raise Exception(u'Nenhum nível encontrado no projeto para lançar os sensores.')

    t, avisos = transacao(u'{} - Sensores de Nível'.format(NOME_FERRAMENTA))
    t.Start()
    criados = 0
    try:
        sym = _obter_simbolo_sensor()
        desloc_x_base = 0.45 / 0.3048  # 45 cm ao lado da boca do poço
        espaco_x = 0.15 / 0.3048       # 15 cm entre sensores
        desloc_z = 0.20 / 0.3048       # 20 cm acima do nível 0

        for idx, etapa in enumerate(ETAPAS_SENSORES):
            if etapa not in faltantes:
                continue
            pt = DB.XYZ(
                p_bomba.X + desloc_x_base + idx * espaco_x,
                p_bomba.Y,
                nivel.Elevation + desloc_z
            )
            try:
                inst = doc.Create.NewFamilyInstance(
                    pt, sym, nivel, DB.Structure.StructuralType.NonStructural)
            except Exception:
                inst = doc.Create.NewFamilyInstance(
                    pt, sym, DB.Structure.StructuralType.NonStructural)
            p_com = inst.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
            if p_com is not None and not p_com.IsReadOnly:
                p_com.Set(_tag_sensor_bomba(etapa, bomba))
            criados += 1

        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou o lançamento dos sensores de nível.')
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return criados, sorted(set(avisos.avisos))


def sensores_existentes_bomba(bomba):
    """Retorna lista de ElementId dos sensores de nível já lançados para esta bomba."""
    ids = []
    if bomba is None:
        return ids
    tags = set(_tag_sensor_bomba(etapa, bomba) for etapa in ETAPAS_SENSORES)
    instancias = (DB.FilteredElementCollector(doc)
                  .OfClass(DB.FamilyInstance)
                  .WhereElementIsNotElementType())
    for inst in instancias:
        try:
            p_com = inst.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
            txt = to_text(p_com.AsString()).strip() if p_com and p_com.HasValue else u''
            if txt in tags:
                ids.append(inst.Id)
        except Exception:
            pass
    return ids


def remover_sensores_nivel(bomba):
    """Remove os sensores de nível lançados para esta bomba."""
    ids = sensores_existentes_bomba(bomba)
    if not ids:
        return 0, []
    t, avisos = transacao(u'{} - Remover Sensores'.format(NOME_FERRAMENTA))
    t.Start()
    try:
        col = List[DB.ElementId]()
        for eid in ids:
            col.Add(eid)
        doc.Delete(col)
        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou a remoção dos sensores.')
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return len(ids), sorted(set(avisos.avisos))


def info_circuito_bomba(bomba):
    """Retorna (tensao_v, polos) do primeiro circuito elétrico conectado à bomba, ou (None, None)."""
    if bomba is None:
        return None, None
    try:
        mep = getattr(bomba, 'MEPModel', None)
        if mep is None:
            return None, None
        sistemas = mep.GetElectricalSystems()
        if not sistemas:
            return None, None
        for sys_el in sistemas:
            tensao_v = None
            polos = None
            p_v = sys_el.get_Parameter(DB.BuiltInParameter.RBS_ELEC_VOLTAGE)
            if p_v is not None and p_v.HasValue:
                try:
                    tensao_v = DB.UnitUtils.ConvertFromInternalUnits(
                        p_v.AsDouble(), DB.UnitTypeId.Volts)
                except Exception:
                    tensao_v = None
            try:
                polos = int(sys_el.PolesNumber)
            except Exception:
                polos = None
            if tensao_v is not None or polos is not None:
                return tensao_v, polos
    except Exception:
        pass
    return None, None


def quadro_conectado_bomba(bomba):
    """Retorna o ElementId do quadro (BaseEquipment) conectado eletricamente à bomba, ou None."""
    if bomba is None:
        return None
    try:
        mep = getattr(bomba, 'MEPModel', None)
        if mep is None:
            return None
        for sys_el in mep.GetElectricalSystems():
            base = getattr(sys_el, 'BaseEquipment', None)
            if base is not None:
                return base.Id
    except Exception:
        pass
    return None


def _configurar_formato_metros(field):
    try:
        fmt = field.GetFormatOptions()
        fmt.UseDefault = False
        fmt.SetUnitTypeId(DB.UnitTypeId.Meters)
        fmt.Accuracy = 0.01
        try:
            fmt.SetSymbolTypeId(DB.ForgeTypeId())
        except Exception:
            pass
        field.SetFormatOptions(fmt)
    except Exception:
        pass


def _formatar_cabecalho_tabela_eletrodos(schedule):
    """Adiciona linha única de legenda abaixo do título explicando NE, ND e REF."""
    try:
        table_data = schedule.GetTableData()
        header = table_data.GetSectionData(DB.SectionType.Header)
        if header is None:
            return

        while header.NumberOfRows > 1:
            header.RemoveRow(header.LastRowNumber)

        first_row = header.FirstRowNumber
        first_col = header.FirstColumnNumber
        last_col = header.LastColumnNumber

        # Remove a linha divisória inferior do título principal e lê seu tamanho de fonte
        tam_titulo = 0.0
        try:
            estilo_titulo = header.GetTableCellStyle(first_row, first_col)
            tam_titulo = estilo_titulo.TextSize
            opts_titulo = estilo_titulo.GetCellStyleOverrideOptions()
            opts_titulo.BorderBottomLineStyle = True
            estilo_titulo.SetCellStyleOverrideOptions(opts_titulo)
            estilo_titulo.BorderBottomLineStyle = DB.ElementId.InvalidElementId
            header.SetCellStyle(first_row, first_col, estilo_titulo)
        except Exception:
            pass

        row_idx = first_row + 1
        header.InsertRow(row_idx)
        header.SetCellText(
            row_idx,
            first_col,
            u'(NE - Nível Estático), (ND - Nível Dinâmico), (REF - Referência: Nível Dinâmico + 10 m)',
        )

        if last_col > first_col:
            try:
                header.MergeCells(DB.TableMergedCell(row_idx, first_col, row_idx, last_col))
            except Exception:
                pass

        try:
            opts = DB.TableCellStyleOverrideOptions()
            opts.HorizontalAlignment = True
            opts.VerticalAlignment = True
            opts.Bold = True
            opts.BorderTopLineStyle = True
            if tam_titulo and tam_titulo > 0:
                opts.FontSize = True
            estilo_nota = DB.TableCellStyle()
            estilo_nota.SetCellStyleOverrideOptions(opts)
            estilo_nota.FontHorizontalAlignment = DB.HorizontalAlignmentStyle.Left
            estilo_nota.FontVerticalAlignment = DB.VerticalAlignmentStyle.Bottom
            estilo_nota.IsFontBold = True
            estilo_nota.BorderTopLineStyle = DB.ElementId.InvalidElementId
            if tam_titulo and tam_titulo > 0:
                estilo_nota.TextSize = tam_titulo * 0.7
            header.SetCellStyle(row_idx, first_col, estilo_nota)
        except Exception:
            pass

        # Centraliza horizontal e verticalmente os cabeçalhos "Tipo de Condutor" e "Seção"
        try:
            body = table_data.GetSectionData(DB.SectionType.Body)
            if body is not None:
                row_hdr = body.FirstRowNumber
                first_bcol = body.FirstColumnNumber
                for col_idx in (first_bcol, first_bcol + 1):
                    if body.IsValidColumnNumber(col_idx):
                        estilo_col = body.GetTableCellStyle(row_hdr, col_idx)
                        opts_col = estilo_col.GetCellStyleOverrideOptions()
                        opts_col.HorizontalAlignment = True
                        opts_col.VerticalAlignment = True
                        estilo_col.SetCellStyleOverrideOptions(opts_col)
                        estilo_col.FontHorizontalAlignment = DB.HorizontalAlignmentStyle.Center
                        estilo_col.FontVerticalAlignment = DB.VerticalAlignmentStyle.Middle
                        body.SetCellStyle(row_hdr, col_idx, estilo_col)
        except Exception:
            pass
    except Exception:
        pass


def _buscar_modelo_vista_tabela(nome_modelo):
    """Procura um modelo de vista de tabela pelo nome (case-insensitive)."""
    alvo = (nome_modelo or u'').strip().lower()
    if not alvo:
        return None
    for vs in DB.FilteredElementCollector(doc).OfClass(DB.ViewSchedule):
        try:
            if vs.IsTemplate and (vs.Name or u'').strip().lower() == alvo:
                return vs
        except Exception:
            continue
    return None


def criar_ou_atualizar_tabela_eletrodos():
    """Cria ou atualiza a tabela exclusiva dos cabos dos eletrodos em Equipamentos elétricos.
    Retorna (schedule, criada_agora, params_criados, avisos, modelo_aplicado).
    """
    t, avisos = transacao(u'{} - Tabela Eletrodos'.format(NOME_FERRAMENTA))
    t.Start()
    try:
        criados = garantir_parametros_eletrodos()
        if criados:
            doc.Regenerate()

        schedule = None
        for vs in DB.FilteredElementCollector(doc).OfClass(DB.ViewSchedule):
            try:
                if not vs.IsTemplate and vs.Name == NOME_TABELA_ELETRODOS:
                    schedule = vs
                    break
            except Exception:
                continue

        criada_agora = schedule is None
        if criada_agora:
            schedule = DB.ViewSchedule.CreateSchedule(
                doc, DB.ElementId(DB.BuiltInCategory.OST_ElectricalEquipment))
            schedule.Name = NOME_TABELA_ELETRODOS
        elif schedule.ViewTemplateId != DB.ElementId.InvalidElementId:
            # Limpa temporariamente o modelo para evitar bloqueio ao reconfigurar campos/filtros
            try:
                schedule.ViewTemplateId = DB.ElementId.InvalidElementId
            except Exception:
                pass

        sched_def = schedule.Definition
        sched_def.ClearFilters()
        try:
            sched_def.ClearSortGroupFields()
        except Exception:
            pass
        for fid in list(sched_def.GetFieldOrder()):
            sched_def.RemoveField(fid)

        sched_def.ShowTitle = True
        sched_def.ShowHeaders = True
        sched_def.ShowGridLines = True
        sched_def.IsItemized = True
        if sched_def.ShowGrandTotal:
            try:
                sched_def.ShowGrandTotalTitle = False
                sched_def.ShowGrandTotalCount = False
            except Exception:
                pass
        sched_def.ShowGrandTotal = False

        por_nome = {}
        for sf in sched_def.GetSchedulableFields():
            try:
                por_nome[sf.GetName(doc)] = sf
            except Exception:
                pass

        colunas = [
            (por_nome.get(PARAM_TIPO_CABO), u'Tipo de Condutor', False, DB.ScheduleHorizontalAlignment.Left, 68.0),
            (por_nome.get(PARAM_SECAO_CABO), u'Seção', False, DB.ScheduleHorizontalAlignment.Center, 22.0),
            (por_nome.get(PARAM_CABO_NE), u'NE', True, DB.ScheduleHorizontalAlignment.Center, 24.0),
            (por_nome.get(PARAM_CABO_ND), u'ND', True, DB.ScheduleHorizontalAlignment.Center, 24.0),
            (por_nome.get(PARAM_CABO_REF), u'REF', True, DB.ScheduleHorizontalAlignment.Center, 24.0),
            (por_nome.get(PARAM_CABO_TOTAL), u'Total', True, DB.ScheduleHorizontalAlignment.Center, 26.0),
        ]

        field_tipo = None
        field_total = None
        for idx, (sf, titulo, eh_metros, alinhamento, _) in enumerate(colunas):
            if sf is None:
                raise Exception(u'Campo "{}" indisponível para a tabela de Equipamentos elétricos.'.format(titulo))
            field = sched_def.AddField(sf)
            field.ColumnHeading = titulo
            try:
                field.HorizontalAlignment = alinhamento
            except Exception:
                pass
            if eh_metros:
                _configurar_formato_metros(field)
            if idx == 0:
                field_tipo = field
            if sf == por_nome.get(PARAM_CABO_TOTAL):
                field_total = field

        if field_tipo is not None:
            try:
                sched_def.AddSortGroupField(
                    DB.ScheduleSortGroupField(field_tipo.FieldId, DB.ScheduleSortOrder.Ascending))
            except Exception:
                pass

        if field_total is not None:
            sched_def.AddFilter(
                DB.ScheduleFilter(field_total.FieldId, DB.ScheduleFilterType.GreaterThan, 0.0))

        doc.Regenerate()

        try:
            body = schedule.GetTableData().GetSectionData(DB.SectionType.Body)
            first_bcol = body.FirstColumnNumber
            for idx, (_, _, _, _, largura_mm) in enumerate(colunas):
                col_idx = first_bcol + idx
                if body.IsValidColumnNumber(col_idx):
                    body.SetColumnWidth(col_idx, largura_mm / 304.8)
            row_hdr = body.FirstRowNumber
            col_ini = first_bcol + 2
            col_fim = first_bcol + 5
            if schedule.CanGroupHeaders(row_hdr, col_ini, row_hdr, col_fim):
                schedule.GroupHeaders(row_hdr, col_ini, row_hdr, col_fim, u'Comprimentos (m)')
        except Exception:
            pass

        modelo_vista = _buscar_modelo_vista_tabela(MODELO_VISTA_TABELA_ELETRODOS)
        modelo_aplicado = False
        if modelo_vista is not None:
            try:
                if not hasattr(schedule, 'IsValidViewTemplate') or schedule.IsValidViewTemplate(modelo_vista.Id):
                    schedule.ViewTemplateId = modelo_vista.Id
                    modelo_aplicado = True
            except Exception:
                pass

        _formatar_cabecalho_tabela_eletrodos(schedule)

        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou a criação da tabela dos cabos dos eletrodos.')
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return schedule, criada_agora, criados, sorted(set(avisos.avisos)), modelo_aplicado


# ==========================================================================
# 4C. PERFIL ESQUEMÁTICO DO POÇO (VISTA DE DESENHO 1:1)
# ==========================================================================
def _sanitizar_nome_vista(nome):
    limpo = re.sub(r'[\\:\{\}\[\]\|;<>\?`~]+', u' ', to_text(nome)).strip()
    limpo = re.sub(r'\s+', u' ', limpo)
    return limpo[:60] if limpo else u'Poço'


def _fmt_num_perfil(v):
    fv = float(v)
    if abs(fv - round(fv)) < 1e-6:
        return to_text(int(round(fv)))
    return u'{:.1f}'.format(fv).replace(u'.', u',')


def gerar_ou_atualizar_vista_perfil_poco(
    nome_bomba,
    ne_m,
    nd_m,
    pbomba_m,
    incluir_eletrodos=True,
    modelo_bomba=u'',
    pot_cv=u'',
    vazao_m3h=None,
    amt_mca=None,
):
    """Cria ou atualiza uma Vista de Desenho (1:1) com o perfil realista do poço."""
    def _mm(val):
        return DB.UnitUtils.ConvertToInternalUnits(float(val), DB.UnitTypeId.Millimeters)

    def _pt(x, y):
        return DB.XYZ(_mm(x), _mm(y), 0.0)

    nome_vista = u'Perfil Esquemático - {}'.format(_sanitizar_nome_vista(nome_bomba))

    vista = None
    criada_agora = False
    for vd in DB.FilteredElementCollector(doc).OfClass(DB.ViewDrafting):
        try:
            if not vd.IsTemplate and to_text(vd.Name).strip().lower() == nome_vista.lower():
                vista = vd
                break
        except Exception:
            pass

    t, avisos = transacao(u'{} - Perfil Esquemático do Poço'.format(NOME_FERRAMENTA))
    t.Start()
    try:
        if vista is None:
            vft_id = None
            for vft in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType):
                if vft.ViewFamily == DB.ViewFamily.Drafting:
                    vft_id = vft.Id
                    break
            if vft_id is None:
                raise Exception(u'Nenhum tipo de Vista de Desenho (Drafting View) encontrado no projeto.')
            vista = DB.ViewDrafting.Create(doc, vft_id)
            vista.Name = nome_vista
            criada_agora = True
        else:
            for cls in (DB.TextNote, DB.FilledRegion, DB.CurveElement):
                for el_old in list(DB.FilteredElementCollector(doc, vista.Id).OfClass(cls)):
                    try:
                        doc.Delete(el_old.Id)
                    except Exception:
                        pass

        try:
            vista.Scale = 1
        except Exception:
            pass

        def _draw_line(x1, y1, x2, y2, ls=None):
            p1, p2 = _pt(x1, y1), _pt(x2, y2)
            if p1.DistanceTo(p2) < _mm(1.0):
                return None
            dc = doc.Create.NewDetailCurve(vista, DB.Line.CreateBound(p1, p2))
            if ls is not None:
                dc.LineStyle = ls
            return dc

        def _draw_rect(x1, y1, x2, y2, ls=None):
            _draw_line(x1, y1, x2, y1, ls)
            _draw_line(x2, y1, x2, y2, ls)
            _draw_line(x2, y2, x1, y2, ls)
            _draw_line(x1, y2, x1, y1, ls)

        def _draw_circle(cx, cy, r, ls=None):
            c = _pt(cx, cy)
            rad = _mm(r)
            for a1, a2 in ((0.0, math.pi), (math.pi, 2.0 * math.pi)):
                dc = doc.Create.NewDetailCurve(
                    vista, DB.Arc.Create(c, rad, a1, a2, DB.XYZ.BasisX, DB.XYZ.BasisY)
                )
                if ls is not None:
                    dc.LineStyle = ls

        solid_pat = None
        for fpe in DB.FilteredElementCollector(doc).OfClass(DB.FillPatternElement):
            try:
                if fpe.GetFillPattern().IsSolidFill:
                    solid_pat = fpe.Id
                    break
            except Exception:
                pass

        inv_ls_id = None
        for gs in DB.FilteredElementCollector(doc).OfClass(DB.GraphicsStyle):
            try:
                if gs.Name and u'invis' in to_text(gs.Name).lower():
                    inv_ls_id = gs.Id
                    break
            except Exception:
                pass

        def _fill_type(name, r, g, b):
            all_frt = list(DB.FilteredElementCollector(doc).OfClass(DB.FilledRegionType))
            target = None
            for frt in all_frt:
                p_n = frt.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
                if p_n is not None and to_text(p_n.AsString()) == name:
                    target = frt
                    break
            if target is None:
                target = all_frt[0].Duplicate(name)
            if solid_pat is not None:
                try:
                    target.ForegroundPatternId = solid_pat
                except Exception:
                    pass
            try:
                target.ForegroundPatternColor = DB.Color(int(r), int(g), int(b))
            except Exception:
                pass
            try:
                target.IsMasking = False
            except Exception:
                pass
            return target.Id

        def _fill_rect(x1, y1, x2, y2, frt_id):
            if abs(x2 - x1) < 1.2 or abs(y2 - y1) < 1.2:
                return None
            cl = DB.CurveLoop()
            p1, p2, p3, p4 = _pt(x1, y1), _pt(x2, y1), _pt(x2, y2), _pt(x1, y2)
            cl.Append(DB.Line.CreateBound(p1, p2))
            cl.Append(DB.Line.CreateBound(p2, p3))
            cl.Append(DB.Line.CreateBound(p3, p4))
            cl.Append(DB.Line.CreateBound(p4, p1))
            loops = List[DB.CurveLoop]()
            loops.Add(cl)
            fr = DB.FilledRegion.Create(doc, frt_id, vista.Id, loops)
            if inv_ls_id is not None:
                try:
                    fr.SetLineStyleId(inv_ls_id)
                except Exception:
                    pass
            return fr

        def _dashed_pattern(name=u'PFV_Tracejado', dash_mm=4.5, gap_mm=2.5):
            for lp in DB.FilteredElementCollector(doc).OfClass(DB.LinePatternElement):
                if to_text(lp.Name) == name:
                    return lp.Id
            try:
                lp = DB.LinePattern(name)
                segs = List[DB.LinePatternSegment]()
                segs.Add(DB.LinePatternSegment(DB.LinePatternSegmentType.Dash, _mm(dash_mm)))
                segs.Add(DB.LinePatternSegment(DB.LinePatternSegmentType.Space, _mm(gap_mm)))
                lp.SetSegments(segs)
                return DB.LinePatternElement.Create(doc, lp).Id
            except Exception:
                return None

        def _line_style(name, r, g, b, weight=2, lp_id=None):
            lines_cat = doc.Settings.Categories.get_Item(DB.BuiltInCategory.OST_Lines)
            subcats = lines_cat.SubCategories
            if subcats.Contains(name):
                sub = subcats.get_Item(name)
            else:
                sub = doc.Settings.Categories.NewSubcategory(lines_cat, name)
            sub.LineColor = DB.Color(int(r), int(g), int(b))
            sub.SetLineWeight(int(weight), DB.GraphicsStyleType.Projection)
            if lp_id is not None:
                try:
                    sub.SetLinePatternId(lp_id, DB.GraphicsStyleType.Projection)
                except Exception:
                    pass
            return sub.GetGraphicsStyle(DB.GraphicsStyleType.Projection)

        def _text_type(name, size_mm, bold=False):
            all_tt = list(DB.FilteredElementCollector(doc).OfClass(DB.TextNoteType))
            target = None
            for tt in all_tt:
                p_n = tt.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
                if p_n is not None and to_text(p_n.AsString()) == name:
                    target = tt
                    break
            if target is None:
                target = all_tt[0].Duplicate(name)
            for bip, val in (
                (DB.BuiltInParameter.TEXT_SIZE, _mm(size_mm)),
                (DB.BuiltInParameter.TEXT_BACKGROUND, 1),
                (DB.BuiltInParameter.TEXT_STYLE_BOLD, 1 if bold else 0),
                (DB.BuiltInParameter.TEXT_WIDTH_SCALE, 1.0),
                (DB.BuiltInParameter.TEXT_FONT, 'Arial'),
            ):
                p = target.get_Parameter(bip)
                if p is not None and not p.IsReadOnly:
                    p.Set(val)
            return target.Id

        lp_dash = _dashed_pattern()
        fr_solo_sup = _fill_type(u'Poco_Solo_Superior', 232, 218, 195)
        fr_solo_inf = _fill_type(u'Poco_Solo_Inferior', 215, 198, 174)
        fr_grama = _fill_type(u'Poco_Grama', 118, 172, 92)
        fr_concreto = _fill_type(u'Poco_Laje_Concreto', 190, 194, 198)
        fr_revest = _fill_type(u'Poco_Revestimento_PVC', 160, 175, 190)
        fr_agua_var = _fill_type(u'Poco_Agua_Rebaixamento', 215, 238, 252)
        fr_agua_perm = _fill_type(u'Poco_Agua_Permanente', 165, 215, 245)
        fr_inox = _fill_type(u'Poco_Bomba_Inox', 185, 192, 200)
        fr_crivo = _fill_type(u'Poco_Bomba_Crivo', 95, 105, 118)
        fr_eletrodo = _fill_type(u'Poco_Eletrodo_Sonda', 230, 125, 20)
        fr_tubo_ed = _fill_type(u'Poco_Tubo_Edutor', 45, 110, 195)

        ls_contorno = _line_style(u'Poco_Contorno', 45, 45, 45, weight=2)
        ls_fino = _line_style(u'Poco_Fino', 95, 95, 95, weight=1)
        ls_agua = _line_style(u'Poco_Nivel_Agua', 0, 130, 205, weight=2, lp_id=lp_dash)
        ls_cabo_bomba = _line_style(u'Poco_Cabo_Forca', 30, 30, 30, weight=2)
        ls_el_ne = _line_style(u'Poco_Cabo_NE', 220, 95, 20, weight=2)
        ls_el_nd = _line_style(u'Poco_Cabo_ND', 190, 60, 20, weight=2)
        ls_el_ref = _line_style(u'Poco_Cabo_REF', 120, 65, 165, weight=2)

        tt_tit = _text_type(u'Poco_Titulo_4.4mm', 4.4, bold=True)
        tt_txt = _text_type(u'Poco_Texto_3.2mm', 3.2, bold=False)
        tt_rod = _text_type(u'Poco_Rodape_2.8mm', 2.8, bold=False)

        def _opts(tt_id, align):
            o = DB.TextNoteOptions(tt_id)
            o.HorizontalAlignment = align
            return o

        opts_tit = _opts(tt_tit, DB.HorizontalTextAlignment.Center)
        opts_l = _opts(tt_txt, DB.HorizontalTextAlignment.Left)
        opts_r = _opts(tt_txt, DB.HorizontalTextAlignment.Right)
        opts_c = _opts(tt_rod, DB.HorizontalTextAlignment.Center)

        tem_niveis = (ne_m is not None and nd_m is not None and nd_m > ne_m and ne_m > 0)
        p_bomba_eff = pbomba_m if (pbomba_m is not None and pbomba_m > 0) else ((nd_m + 10.0) if tem_niveis else 50.0)
        p_ref_m = min(p_bomba_eff, nd_m + 10.0) if tem_niveis else None
        p_fundo_m = max(p_bomba_eff, p_ref_m if p_ref_m else p_bomba_eff) + 12.0

        w_int = 32.0
        t_wall = 3.0
        x_il, x_ir = -w_int / 2.0, w_int / 2.0
        x_ol, x_or = x_il - t_wall, x_ir + t_wall
        x_soil_l, x_soil_r = -42.0, 42.0
        y_solo = 0.0
        h_poco = 200.0
        y_fundo = -h_poco

        def _depth_y(dm):
            return y_solo - (float(dm) / float(p_fundo_m)) * h_poco

        y_bomba = _depth_y(p_bomba_eff)
        y_ne = _depth_y(ne_m) if tem_niveis else _depth_y(p_bomba_eff * 0.45)
        y_nd = _depth_y(nd_m) if tem_niveis else None
        y_ref = _depth_y(p_ref_m) if p_ref_m is not None else None

        # 1. Camadas de solo + grama + laje sanitaria
        _fill_rect(x_soil_l, y_ne, x_ol, y_solo - 2.5, fr_solo_sup)
        _fill_rect(x_or, y_ne, x_soil_r, y_solo - 2.5, fr_solo_sup)
        _fill_rect(x_soil_l, y_fundo - 8.0, x_ol, y_ne, fr_solo_inf)
        _fill_rect(x_or, y_fundo - 8.0, x_soil_r, y_ne, fr_solo_inf)
        _fill_rect(x_ol, y_fundo - 8.0, x_or, y_fundo, fr_solo_inf)
        _fill_rect(x_soil_l, y_solo - 2.5, -26.0, y_solo, fr_grama)
        _fill_rect(26.0, y_solo - 2.5, x_soil_r, y_solo, fr_grama)

        _fill_rect(-26.0, y_solo - 5.0, x_ol, y_solo + 2.0, fr_concreto)
        _fill_rect(x_or, y_solo - 5.0, 26.0, y_solo + 2.0, fr_concreto)
        _draw_rect(-26.0, y_solo - 5.0, 26.0, y_solo + 2.0, ls_contorno)

        # 2. Coluna d'agua interna (se NE e ND definidos)
        if tem_niveis:
            _fill_rect(x_il, y_nd, x_ir, y_ne, fr_agua_var)
            _fill_rect(x_il, y_fundo, x_ir, y_nd, fr_agua_perm)

        # 3. Tubo de revestimento + filtro inferior + tampa metalica
        _fill_rect(x_ol, y_fundo, x_il, y_solo + 4.0, fr_revest)
        _fill_rect(x_ir, y_fundo, x_or, y_solo + 4.0, fr_revest)
        _draw_rect(x_ol, y_fundo, x_il, y_solo + 4.0, ls_contorno)
        _draw_rect(x_ir, y_fundo, x_or, y_solo + 4.0, ls_contorno)
        _draw_line(x_ol, y_fundo, x_or, y_fundo, ls_contorno)

        y_flt = y_fundo + 6.0
        while y_flt < y_bomba + 12.0:
            _draw_line(x_ol, y_flt, x_il, y_flt, ls_fino)
            _draw_line(x_ir, y_flt, x_or, y_flt, ls_fino)
            y_flt += 4.0

        _fill_rect(x_ol - 2.0, y_solo + 4.0, x_or + 2.0, y_solo + 7.5, fr_inox)
        _draw_rect(x_ol - 2.0, y_solo + 4.0, x_or + 2.0, y_solo + 7.5, ls_contorno)

        # 4. Edutora + cavalete de superficie + manometro + registro
        x_ed_l, x_ed_r = -5.5, -1.5
        y_b_top = y_bomba + 11.0
        y_b_bot = y_bomba - 11.0
        _fill_rect(x_ed_l, y_b_top, x_ed_r, y_solo + 16.0, fr_tubo_ed)
        _draw_rect(x_ed_l, y_b_top, x_ed_r, y_solo + 16.0, ls_contorno)
        _fill_rect(-38.0, y_solo + 12.0, x_ed_l, y_solo + 16.0, fr_tubo_ed)
        _draw_rect(-38.0, y_solo + 12.0, x_ed_l, y_solo + 16.0, ls_contorno)

        _draw_line(-14.0, y_solo + 16.0, -14.0, y_solo + 19.0, ls_contorno)
        _draw_circle(-14.0, y_solo + 22.0, 3.0, ls_contorno)
        _draw_line(-14.0, y_solo + 22.0, -12.0, y_solo + 23.5, ls_contorno)

        _draw_line(-28.0, y_solo + 11.0, -22.0, y_solo + 17.0, ls_contorno)
        _draw_line(-28.0, y_solo + 17.0, -22.0, y_solo + 11.0, ls_contorno)
        _draw_line(-28.0, y_solo + 11.0, -28.0, y_solo + 17.0, ls_contorno)
        _draw_line(-22.0, y_solo + 11.0, -22.0, y_solo + 17.0, ls_contorno)

        # 5. Bomba submersa realista + cabo de forca com abracadeiras
        _fill_rect(-8.5, y_b_bot, 1.5, y_b_top, fr_inox)
        _draw_rect(-8.5, y_b_bot, 1.5, y_b_top, ls_contorno)
        _draw_line(-8.5, y_b_top - 2.5, 1.5, y_b_top - 2.5, ls_contorno)
        _fill_rect(-8.5, y_bomba - 2.5, 1.5, y_bomba + 2.5, fr_crivo)
        _draw_rect(-8.5, y_bomba - 2.5, 1.5, y_bomba + 2.5, ls_contorno)
        _draw_line(-8.5, y_b_bot + 3.0, 1.5, y_b_bot + 3.0, ls_contorno)

        _draw_line(-7.2, y_b_top, -7.2, y_solo + 7.5, ls_cabo_bomba)
        y_clamp = y_b_top + 14.0
        while y_clamp < y_solo - 6.0:
            _draw_line(-7.8, y_clamp, -1.0, y_clamp, ls_cabo_bomba)
            y_clamp += 18.0

        align_texts = []

        # 6. Niveis d'agua NE e ND + cotas a esquerda
        if tem_niveis:
            for y_lvl, lbl_lvl in (
                (y_ne, u'NE = {} m'.format(_fmt_num_perfil(ne_m))),
                (y_nd, u'ND = {} m'.format(_fmt_num_perfil(nd_m))),
            ):
                _draw_line(x_il, y_lvl, x_ir, y_lvl, ls_agua)
                _draw_line(x_ol, y_lvl, x_soil_l - 8.0, y_lvl, ls_fino)
                tx = x_ol - 12.0
                _draw_line(tx - 2.5, y_lvl + 3.5, tx + 2.5, y_lvl + 3.5, ls_agua)
                _draw_line(tx - 2.5, y_lvl + 3.5, tx, y_lvl, ls_agua)
                _draw_line(tx + 2.5, y_lvl + 3.5, tx, y_lvl, ls_agua)
                tn = DB.TextNote.Create(doc, vista.Id, _pt(x_soil_l - 10.0, y_lvl), lbl_lvl, opts_r)
                align_texts.append((tn, y_lvl))

        _draw_line(-8.5, y_bomba, x_soil_l - 8.0, y_bomba, ls_fino)
        b_info = []
        if modelo_bomba:
            b_info.append(modelo_bomba)
        if pot_cv:
            b_info.append(u'{} CV'.format(pot_cv) if u'cv' not in to_text(pot_cv).lower() else pot_cv)
        lbl_bomba_txt = u'BOMBA SUBMERSA = {} m'.format(_fmt_num_perfil(p_bomba_eff))
        if b_info:
            lbl_bomba_txt += u'\n' + u' • '.join(b_info)
        tn_b = DB.TextNote.Create(doc, vista.Id, _pt(x_soil_l - 10.0, y_bomba), lbl_bomba_txt, opts_r)
        try:
            ft_b = tn_b.GetFormattedText()
            l0 = ft_b.GetPlainText().splitlines()[0]
            if l0:
                ft_b.SetBoldStatus(DB.TextRange(0, len(l0)), True)
                tn_b.SetFormattedText(ft_b)
        except Exception:
            pass
        align_texts.append((tn_b, y_bomba))

        _draw_line(x_soil_l, y_solo, x_soil_l - 8.0, y_solo, ls_fino)
        tn_0 = DB.TextNote.Create(doc, vista.Id, _pt(x_soil_l - 10.0, y_solo), u'0,0 m (Terreno)', opts_r)
        align_texts.append((tn_0, y_solo))

        # 7. Eletrodos de nivel (somente quando incluir_eletrodos=True)
        if incluir_eletrodos and tem_niveis:
            _fill_rect(3.0, y_solo + 7.5, 15.0, y_solo + 11.0, fr_concreto)
            _draw_rect(3.0, y_solo + 7.5, 15.0, y_solo + 11.0, ls_contorno)
            _draw_line(15.0, y_solo + 9.2, 30.0, y_solo + 9.2, ls_el_ne)
            tn_qcb = DB.TextNote.Create(doc, vista.Id, _pt(32.0, y_solo + 9.2), u'Para QCB / Inversor', opts_l)
            align_texts.append((tn_qcb, y_solo + 9.2))

            eletrodos = [
                (5.5, y_ne, ls_el_ne, u'ELETRODO NE (MÁX.) — {} m'.format(_fmt_num_perfil(ne_m))),
                (9.5, y_nd, ls_el_nd, u'ELETRODO ND (MÍN.) — {} m'.format(_fmt_num_perfil(nd_m))),
                (13.5, y_ref, ls_el_ref, u'ELETRODO REF — {} m'.format(_fmt_num_perfil(p_ref_m))),
            ]
            for xe, ye, ls_el, lbl_el in eletrodos:
                _draw_line(xe, y_solo + 7.5, xe, ye + 2.8, ls_el)
                _fill_rect(xe - 1.1, ye - 2.8, xe + 1.1, ye + 2.8, fr_eletrodo)
                _draw_rect(xe - 1.1, ye - 2.8, xe + 1.1, ye + 2.8, ls_contorno)
                _draw_line(xe - 1.1, ye + 1.2, xe + 1.1, ye + 1.2, ls_contorno)
                _draw_line(xe + 1.1, ye, x_soil_r + 10.0, ye, ls_fino)
                tn_e = DB.TextNote.Create(doc, vista.Id, _pt(x_soil_r + 12.0, ye), lbl_el, opts_l)
                try:
                    ft_e = tn_e.GetFormattedText()
                    le0 = ft_e.GetPlainText().splitlines()[0]
                    if le0:
                        ft_e.SetBoldStatus(DB.TextRange(0, len(le0)), True)
                        tn_e.SetFormattedText(ft_e)
                except Exception:
                    pass
                align_texts.append((tn_e, ye))

        tn_ad = DB.TextNote.Create(doc, vista.Id, _pt(-40.0, y_solo + 14.0), u'Adutora', opts_r)
        align_texts.append((tn_ad, y_solo + 14.0))

        DB.TextNote.Create(doc, vista.Id, _pt(0.0, y_solo + 34.0), u'PERFIL ESQUEMÁTICO DO POÇO', opts_tit)

        rodape_partes = []
        if vazao_m3h:
            rodape_partes.append(u'Q = {} m³/h'.format(_fmt_num_perfil(vazao_m3h)))
        if amt_mca:
            rodape_partes.append(u'AMT = {} mca'.format(_fmt_num_perfil(amt_mca)))
        if incluir_eletrodos and tem_niveis:
            rodape_partes.append(u'Cabos dos eletrodos: 3×2,5 mm² HEPR/EPR 0,6/1 kV')
        else:
            rodape_partes.append(u'Sem sensores de nível')
        rodape_partes.append(u'(sem escala)')
        DB.TextNote.Create(doc, vista.Id, _pt(0.0, y_fundo - 14.0), u' | '.join(rodape_partes), opts_c)

        doc.Regenerate()
        for tn_item, target_y in align_texts:
            bb = tn_item.get_BoundingBox(vista)
            if bb is not None:
                dy = target_y - ((bb.Min.Y / _mm(1.0)) + (bb.Max.Y / _mm(1.0))) / 2.0
                DB.ElementTransformUtils.MoveElement(doc, tn_item.Id, DB.XYZ(0.0, _mm(dy), 0.0))

        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou a geração do Perfil do Poço.')
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise

    return vista, criada_agora, sorted(set(avisos.avisos))


def gerar_ficha_tecnica_inversor(nome_bomba, blocos_ficha):
    """Cria ou atualiza uma Vista de Desenho (1:1) com a Ficha Técnica do Sistema FV em blocos empilhados."""
    def _mm(val):
        return DB.UnitUtils.ConvertToInternalUnits(float(val), DB.UnitTypeId.Millimeters)

    def _pt(x, y):
        return DB.XYZ(_mm(x), _mm(y), 0.0)

    nome_vista = u'Ficha Técnica FV - {}'.format(_sanitizar_nome_vista(nome_bomba))

    vista = None
    criada_agora = False
    for vd in DB.FilteredElementCollector(doc).OfClass(DB.ViewDrafting):
        try:
            if not vd.IsTemplate and to_text(vd.Name).strip().lower() == nome_vista.lower():
                vista = vd
                break
        except Exception:
            pass

    t, avisos = transacao(u'{} - Ficha Técnica FV'.format(NOME_FERRAMENTA))
    t.Start()
    try:
        if vista is None:
            vft_id = None
            for vft in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType):
                if vft.ViewFamily == DB.ViewFamily.Drafting:
                    vft_id = vft.Id
                    break
            if vft_id is None:
                raise Exception(u'Nenhum tipo de Vista de Desenho (Drafting View) encontrado no projeto.')
            vista = DB.ViewDrafting.Create(doc, vft_id)
            vista.Name = nome_vista
            criada_agora = True
        else:
            for cls in (DB.TextNote, DB.FilledRegion, DB.CurveElement):
                for el_old in list(DB.FilteredElementCollector(doc, vista.Id).OfClass(cls)):
                    try:
                        doc.Delete(el_old.Id)
                    except Exception:
                        pass

        try:
            vista.Scale = 1
        except Exception:
            pass

        def _line_style(name, r, g, b, weight=1):
            lines_cat = doc.Settings.Categories.get_Item(DB.BuiltInCategory.OST_Lines)
            sub = None
            for sc in lines_cat.SubCategories:
                if sc.Name == name:
                    sub = sc
                    break
            if sub is None:
                sub = doc.Settings.Categories.NewSubcategory(lines_cat, name)
            sub.LineColor = DB.Color(int(r), int(g), int(b))
            sub.SetLineWeight(int(weight), DB.GraphicsStyleType.Projection)
            return sub.GetGraphicsStyle(DB.GraphicsStyleType.Projection)

        def _text_type(name, size_mm, bold=False):
            all_tt = list(DB.FilteredElementCollector(doc).OfClass(DB.TextNoteType))
            target = None
            for tt in all_tt:
                p_n = tt.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
                if p_n is not None and to_text(p_n.AsString()) == name:
                    target = tt
                    break
            if target is None:
                target = all_tt[0].Duplicate(name)
            for bip, val in (
                (DB.BuiltInParameter.TEXT_SIZE, _mm(size_mm)),
                (DB.BuiltInParameter.TEXT_BACKGROUND, 1),
                (DB.BuiltInParameter.TEXT_STYLE_BOLD, 1 if bold else 0),
                (DB.BuiltInParameter.TEXT_WIDTH_SCALE, 1.0),
                (DB.BuiltInParameter.TEXT_FONT, 'Arial'),
            ):
                p = target.get_Parameter(bip)
                if p is not None and not p.IsReadOnly:
                    try:
                        p.Set(val)
                    except Exception:
                        pass
            return target.Id

        def _draw_line(x1, y1, x2, y2, ls=None):
            dc = doc.Create.NewDetailCurve(vista, DB.Line.CreateBound(_pt(x1, y1), _pt(x2, y2)))
            if ls is not None:
                dc.LineStyle = ls
            return dc

        ls_grade = _line_style(u'PhaseBIM_Ficha_Grade', 140, 145, 155, weight=1)
        tt_hdr = _text_type(u'PhaseBIM_Ficha_Cab', 2.3, bold=True)
        tt_cel = _text_type(u'PhaseBIM_Ficha_Cel', 2.1, bold=False)

        opts_h_c = DB.TextNoteOptions(tt_hdr)
        opts_h_c.HorizontalAlignment = DB.HorizontalTextAlignment.Center
        opts_l = DB.TextNoteOptions(tt_cel)
        opts_l.HorizontalAlignment = DB.HorizontalTextAlignment.Left
        opts_c = DB.TextNoteOptions(tt_cel)
        opts_c.HorizontalAlignment = DB.HorizontalTextAlignment.Center

        col1_w = 114.0
        col2_w = 42.0
        total_w = col1_w + col2_w
        row_h = 6.2
        hdr_h = 6.8
        gap_blocos = 5.0

        y_cur = 0.0
        for bloco in blocos_ficha:
            y_bloco_top = y_cur
            # Linha superior do bloco
            _draw_line(0.0, y_cur, total_w, y_cur, ls_grade)

            # Cabeçalho mesclado centralizado em negrito
            DB.TextNote.Create(
                doc, vista.Id, _pt(total_w / 2.0, y_cur - 1.7),
                to_text(bloco['titulo']).upper(),
                opts_h_c
            )
            y_cur -= hdr_h
            _draw_line(0.0, y_cur, total_w, y_cur, ls_grade)

            # Linhas de dados
            for carac, info in bloco['linhas']:
                y_row_top = y_cur
                y_row_bot = y_cur - row_h
                DB.TextNote.Create(doc, vista.Id, _pt(2.4, y_row_top - 1.5), to_text(carac), opts_l)
                if info is not None:
                    DB.TextNote.Create(doc, vista.Id, _pt(col1_w + col2_w / 2.0, y_row_top - 1.5), to_text(info), opts_c)
                    _draw_line(col1_w, y_row_top, col1_w, y_row_bot, ls_grade)
                _draw_line(0.0, y_row_bot, total_w, y_row_bot, ls_grade)
                y_cur = y_row_bot

            # Rodapé mesclado (modelo / equivalente técnico)
            rodape = to_text(bloco.get('rodape') or u'').strip()
            if rodape:
                y_rod_bot = y_cur - row_h
                DB.TextNote.Create(doc, vista.Id, _pt(2.4, y_cur - 1.5), rodape.upper(), opts_l)
                _draw_line(0.0, y_rod_bot, total_w, y_rod_bot, ls_grade)
                y_cur = y_rod_bot

            # Bordas laterais do bloco
            _draw_line(0.0, y_bloco_top, 0.0, y_cur, ls_grade)
            _draw_line(total_w, y_bloco_top, total_w, y_cur, ls_grade)
            y_cur -= gap_blocos

        doc.Regenerate()
        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou a criação da Ficha Técnica.')
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise

    return vista, criada_agora, sorted(set(avisos.avisos))


# ==========================================================================
# 5. JANELA: MONTAGEM E DESTINO DA GRAVAÇÃO
# ==========================================================================
class Janela(forms.WPFWindow):

    def __init__(self, bombas, inicial, json_dados=None, usar_rede=True, resultado_inicial=None,
                 selecionar_quadro_id=None, selecionar_qpbb_id=None):
        forms.WPFWindow.__init__(self, XAML_FILE)
        phase_ui.aplicar_tema_md3(self)
        self.rotulos = [b[0] for b in bombas]
        self.bombas = [b[1] for b in bombas]
        self.indice = inicial
        self.carregando = True
        self.carregando_eletrodos = False
        self.trocando = False
        self.problemas = []
        self.tabela_criada = None
        self.abrir_tabela_ao_fechar = None
        self.pedir_eletrodutos = False
        self.pedir_lancar_quadro = False
        self.pedir_lancar_quadro_tipo = None
        self._quadros_json_itens = []
        self._qpbb_json_item = None
        self._selecionar_qpbb_id_inicial = selecionar_qpbb_id
        self.gerado_bomba = None
        self.gerado_quadro = None
        self._cabo_json = None
        self._ultimo_json_dados = None
        self.campos = {'Tensao': self.TxtTensao, 'Potencia': self.TxtPotencia,
                       'Vazao': self.TxtVazao, 'MCA': self.TxtMCA, 'Corrente': self.TxtCorrente,
                       'FatorPotencia': self.TxtFatorPotencia, 'Rendimento': self.TxtRendimento,
                       'Profundidade': self.TxtProfundidade}

        self.TxtContexto.Text = u'Projeto ativo: {}'.format(doc.Title)
        self.TxtBombasTotal.Text = (u'1 bomba no projeto' if len(self.bombas) == 1
                                     else u'{} bombas no projeto'.format(len(self.bombas)))
        self.rotulos_base = list(self.rotulos)
        self.atualizar_lista_bombas(selecionar_indice=inicial)
        self.definir_bomba(inicial)
        self.carregar_quadros(selecionar_id=selecionar_quadro_id, selecionar_qpbb_id=selecionar_qpbb_id)
        self.carregar_inversores()
        self.carregar_campos_eletrodos(carregar_qcb=True)
        self.atualizar_status_sensores()
        self.atualizar_aviso_circuito()
        self.atualizar_destaque_cards()

        if hasattr(self, 'ChkRedeEletrodutos'):
            self.ChkRedeEletrodutos.IsChecked = bool(usar_rede)
        if json_dados is not None:
            self._aplicar_json_dados(json_dados, silencioso=True)
        if resultado_inicial is not None:
            self.mostrar_resultado(resultado_inicial[0], resultado_inicial[1])

        self.CmbBomba.SelectionChanged += self.bomba_mudou
        self.CmbFase.SelectionChanged += self.dado_mudou
        self.TxtFase.TextChanged += self.dado_mudou
        for ctrl in self.campos.values():
            ctrl.TextChanged += self.dado_mudou
        self.TxtBombaNovo.TextChanged += lambda s, e: self.atualizar_destaque_cards()
        self.TxtQuadroNovo.TextChanged += lambda s, e: self.atualizar_destaque_cards()
        self.CmbQuadros.SelectionChanged += lambda s, e: self.atualizar_quadro()
        self.CmbInversorFabricante.SelectionChanged += lambda s, e: self.atualizar_inversor()
        self.CmbInversores.SelectionChanged += self.inversor_selecao_mudou
        if hasattr(self, 'CmbInversorDeye'):
            self.CmbInversorDeye.ItemsSource = [
                u'{} ({} kW • {})'.format(d['modelo'], d['pot_kw'], d['rede_ca'])
                for d in CATALOGO_DEYE_HIBRIDO
            ]
            self.CmbInversorDeye.SelectedIndex = 9  # SUN-8K-SG05LP3-EU-SM2
            self.CmbInversorDeye.SelectionChanged += lambda s, e: self.atualizar_inversor()
        self.TxtCorrenteInversor.TextChanged += lambda s, e: self.atualizar_inversor()
        self.BtnZoomBomba.Click += lambda s, e: self.zoom_elemento(self.element, u'bomba')
        self.BtnZoomQuadro.Click += lambda s, e: self.zoom_elemento(self.quadro_atual(), u'quadro')
        self.BtnZoomInversor.Click += lambda s, e: self.zoom_elemento(self.inversor_atual(), u'inversor')
        self.BtnGravarDados.Click += lambda s, e: self.executar(['dados'])
        self.BtnGravarBomba.Click += lambda s, e: self.executar(['bomba'])
        self.BtnGravarQuadro.Click += lambda s, e: self.executar(['quadro'])
        self.BtnGravarInversor.Click += lambda s, e: self.executar(['inversor'])
        if hasattr(self, 'BtnCriarFichaInversor'):
            self.BtnCriarFichaInversor.Click += self.criar_ficha_inversor_click
        self.BtnLancarSensores.Click += self.lancar_sensores_click
        self.BtnRemoverSensores.Click += self.remover_sensores_click
        if hasattr(self, 'BtnAplicarDimQuadro'):
            self.BtnAplicarDimQuadro.Click += self.aplicar_dim_quadro_click
        if hasattr(self, 'BtnLancarQuadro'):
            self.BtnLancarQuadro.Click += self.lancar_quadro_click
        if hasattr(self, 'CmbQuadroJsonAlvo'):
            self.CmbQuadroJsonAlvo.SelectionChanged += lambda s, e: self._quadro_json_alvo_mudou()
        if hasattr(self, 'CmbQpbb'):
            self.CmbQpbb.SelectionChanged += lambda s, e: self.atualizar_qpbb()
        if hasattr(self, 'BtnZoomQpbb'):
            self.BtnZoomQpbb.Click += lambda s, e: self.zoom_elemento(self.qpbb_atual(), u'QPBB')
        if hasattr(self, 'BtnAplicarDimQpbb'):
            self.BtnAplicarDimQpbb.Click += self.aplicar_dim_qpbb_click
        if hasattr(self, 'BtnLancarQpbb'):
            self.BtnLancarQpbb.Click += self.lancar_qpbb_click
        if hasattr(self, 'BtnGravarQpbb'):
            self.BtnGravarQpbb.Click += self.gravar_qpbb_click
        if hasattr(self, 'TxtQpbbNovo'):
            self.TxtQpbbNovo.TextChanged += lambda s, e: self.atualizar_status_aba_qpbb()
        self.BtnLancarCaboEletroduto.Click += self.lancar_cabo_eletroduto_click
        self.BtnGravarTodos.Click += self.fazer_selecionados
        self.BtnImportarJson.Click += self.importar_json
        self.BtnCancelar.Click += lambda s, e: self.Close()
        self.CmbQuadroMarca.SelectionChanged += self.quadro_marca_mudou
        self.TxtEletrodoPNE.TextChanged += self.eletrodo_dado_mudou
        self.TxtEletrodoPND.TextChanged += self.eletrodo_dado_mudou
        self.BtnGravarEletrodos.Click += self.gravar_eletrodos
        self.BtnZerarEletrodos.Click += self.zerar_eletrodos
        self.BtnGerarPerfilPoco.Click += self.gerar_perfil_poco_click
        self.BtnCriarTabelaEletrodos.Click += self.criar_tabela_eletrodos
        self.BtnResultadoAbrirTabela.Click += self.abrir_tabela_resultado
        self.BtnResultadoOk.Click += lambda s, e: self.fechar_resultado()
        self.BtnResultadoSelecionar.Click += self.selecionar_problemas
        self.BtnResultadoTxt.Click += self.salvar_problemas_txt
        self.Closing += self.ao_fechar
        self.PreviewKeyDown += self.tecla_atalho

    # ---------------------------------------------------------------- bomba e dados
    def definir_bomba(self, indice):
        self.element = self.bombas[indice]
        self.elem_type = doc.GetElement(self.element.GetTypeId())
        self._json_extras = {}
        self._cabo_json = None
        self._ultimo_json_dados = None
        self._atualizar_status_cabo_json()
        self.ler_dados()
        self.gerar_textos(forcar=True)
        self.atualizar_bomba()
        if getattr(self, 'quadros', None) is not None:
            self._selecionar_quadro_para_bomba()
            self.atualizar_quadro()
            self.carregar_campos_eletrodos(carregar_qcb=False)
        self.atualizar_status_sensores()
        self.atualizar_aviso_circuito()
        self.atualizar_destaque_cards()

    def bomba_mudou(self, sender, e):
        if self.trocando:
            return
        novo = self.CmbBomba.SelectedIndex
        if novo < 0 or novo == self.indice:
            return
        if self.alteracoes() and not forms.alert(
                u'Os dados editados desta bomba ainda não foram gravados. Trocar de bomba e descartar?',
                title=u'Dados não gravados', yes=True, no=True):
            self.trocando = True
            self.CmbBomba.SelectedIndex = self.indice
            self.trocando = False
            return
        self.indice = novo
        self.definir_bomba(novo)

    def ler_dados(self):
        """Preenche os campos com o que está na bomba."""
        self.carregando = True
        self.info = {}
        el, tipo = self.element, self.elem_type

        p, no_tipo = localizar_dado(el, tipo, PARAMETROS_BOMBA[0])
        self.info['Fase'] = (p, no_tipo, ROTULO_FASE)
        raw = (valor_bruto(p) or u'').strip()
        self.fase_lista = p is not None and not p.IsReadOnly and p.StorageType == DB.StorageType.Integer
        self.CmbFase.Visibility = Visibility.Visible if self.fase_lista else Visibility.Collapsed
        self.TxtFase.Visibility = Visibility.Collapsed if self.fase_lista else Visibility.Visible
        if self.fase_lista:
            self.CmbFase.SelectedIndex = INDICE_FASE.get(raw, -1)
        else:
            self.TxtFase.Text = self.nome_fase(raw) if raw else SEM_VALOR
            self.preparar_campo(self.TxtFase, p)

        self._prof_eh_elevacao = False
        for chave, nomes, rotulo, casas in DADOS:
            if chave == 'Profundidade':
                p, no_tipo, eh_elev = localizar_profundidade_param(el, tipo, nomes)
                self._prof_eh_elevacao = eh_elev
                self.info[chave] = (p, no_tipo, rotulo)
                if eh_elev and p is not None and p.HasValue:
                    try:
                        elev_m = interno_para_metros(p.AsDouble())
                        txt_prof = format_number(to_text(abs(elev_m)), casas) if elev_m < -1e-6 else SEM_VALOR
                    except Exception:
                        txt_prof = SEM_VALOR
                    self.campos[chave].Text = txt_prof
                else:
                    self.campos[chave].Text = format_number(valor_bruto(p), casas)
                self.preparar_campo(self.campos[chave], p)
                continue
            p, no_tipo = localizar_dado(el, tipo, nomes)
            self.info[chave] = (p, no_tipo, rotulo)
            self.campos[chave].Text = format_number(valor_bruto(p), casas)
            self.preparar_campo(self.campos[chave], p)

        self.originais = dict((chave, self.valor_campo(chave)) for chave in self.info)
        self.carregando = False
        self.atualizar_campos()
        self.mostrar_destino_dados()
        self.atualizar_aviso_circuito()
        self.atualizar_destaque_cards()
        if hasattr(self, 'TxtCorrenteInversor'):
            corr_bomba = self.valor_campo('Corrente')
            if corr_bomba == SEM_VALOR:
                corr_bomba = u''
            self.TxtCorrenteInversor.Text = to_text(corr_bomba or u'')
        self.atualizar_inversor()
        if self._ultimo_json_dados is None and not getattr(self, '_carregando_sessao', False):
            cached = carregar_cache_json_sessao(self.element)
            if cached is not None:
                self._carregando_sessao = True
                try:
                    self._aplicar_json_dados(cached, silencioso=True)
                finally:
                    self._carregando_sessao = False

    def motivo_bloqueio(self, p):
        if p is None:
            return u'Este parâmetro não existe nesta bomba.'
        if p.IsReadOnly:
            return u'Somente leitura: o valor vem de fórmula ou da própria família.'
        return None

    def preparar_campo(self, ctrl, p):
        """Campo que o Revit não deixa alterar: cinza, itálico e com o motivo."""
        motivo = self.motivo_bloqueio(p)
        ctrl.IsReadOnly = motivo is not None
        ctrl.FontStyle = FontStyles.Italic if motivo else FontStyles.Normal
        ctrl.ToolTip = motivo

    def valor_campo(self, chave):
        if chave == 'Fase':
            if self.fase_lista:
                i = self.CmbFase.SelectedIndex
                return (u'1', u'3')[i] if i in (0, 1) else u''   # lista: Monofásica, Trifásico
            return to_text(self.TxtFase.Text).strip()
        return to_text(self.campos[chave].Text).strip()

    def alteracoes(self):
        """[(parâmetro, rótulo, antes, depois)] só do que o projetista mudou."""
        saida = []
        for chave in ['Fase'] + [d[0] for d in DADOS]:
            p, _, rotulo = self.info[chave]
            depois = self.valor_campo(chave)
            if p is not None and not p.IsReadOnly and depois != self.originais[chave]:
                if chave == 'Profundidade' and getattr(self, '_prof_eh_elevacao', False):
                    num_p = valor_numero(depois)
                    if num_p is not None and num_p > 0:
                        depois_gravar = u'-' + to_text(depois).lstrip(u'+-')
                        saida.append((p, rotulo + u' (Elevação)', self.originais[chave], depois_gravar))
                        continue
                saida.append((p, rotulo, self.originais[chave], depois))
        extras = getattr(self, '_json_extras', {}) or {}
        for nomes_param, (rotulo_ex, valor_ex) in extras.items():
            lista_nomes = list(nomes_param) if isinstance(nomes_param, (tuple, list)) else [nomes_param]
            p_ex, _ = localizar_dado(self.element, self.elem_type, lista_nomes)
            if p_ex is not None and not p_ex.IsReadOnly and valor_ex:
                antes_ex = format_number(valor_bruto(p_ex))
                if valor_ex != antes_ex:
                    saida.append((p_ex, rotulo_ex, antes_ex, valor_ex))
        return saida

    def importar_json(self, sender, e):
        caminho = forms.pick_file(
            file_ext='json',
            title=u'Importar JSON (Phase-Pump ou Phase-Solar)',
        )
        if not caminho:
            return
        try:
            with codecs.open(caminho, 'r', encoding='utf-8') as f:
                dados = json.load(f)
        except Exception as ex:
            forms.alert(u'Não foi possível ler o arquivo JSON:\n{}'.format(ex), title=u'Erro ao importar')
            return
        self._aplicar_json_dados(dados, silencioso=False)

    def _aplicar_json_dados(self, dados, silencioso=False):
        proj = dados.get('projeto') or dados.get('poco') or {}
        cargas = dados.get('cargas') or []
        bomba_solar = dados.get('bomba') or {}
        if cargas:
            carga = cargas[0]
        elif isinstance(bomba_solar, dict) and bomba_solar:
            carga = bomba_solar
        elif isinstance(dados, dict) and 'potenciaHP' in dados:
            carga = dados
        else:
            carga = {}
        inv_json = dados.get('inversor') or {}
        if not proj and not carga and not inv_json:
            if not silencioso:
                forms.alert(u'Arquivo JSON sem dados válidos de bomba ou inversor.', title=u'Aviso')
            return

        self._ultimo_json_dados = dados

        def fmt_num_br(val, casas=None):
            if val is None or val == u'':
                return None
            try:
                num = float(val)
            except Exception:
                return None
            if casas is not None:
                return (u'{0:.' + to_text(casas) + u'f}').format(num).replace(u'.', u',')
            if num.is_integer():
                return to_text(int(num))
            return u'{:.2f}'.format(num).rstrip(u'0').rstrip(u'.').replace(u'.', u',')

        # 1) Fase
        fases = carga.get('fases')
        if fases in (1, 3, '1', '3'):
            f_str = to_text(int(fases))
            if self.fase_lista:
                self.CmbFase.SelectedIndex = INDICE_FASE.get(f_str, 0)
            else:
                self.TxtFase.Text = self.nome_fase(f_str)

        # 2) Tensão, Potência, Vazão e MCA
        mapa_campos = [
            ('Tensao', carga.get('tensaoV'), None),
            ('Potencia', carga.get('potenciaHP'), 1),
            ('Vazao', proj.get('vazao_m3h'), None),
            ('MCA', proj.get('amt_mca'), None),
        ]
        for chave, val, casas in mapa_campos:
            txt = fmt_num_br(val, casas)
            if txt is not None and not self.campos[chave].IsReadOnly:
                self.campos[chave].Text = txt

        # 3) Especificação da bomba (REF.: EBARA <modelo>)
        modelo = carga.get('modelo_bomba') or carga.get('modelo') or u''
        fab = carga.get('fabricante') or u'EBARA'
        if modelo:
            self.TxtBombaMarca.Text = u'REF.: {} {}'.format(fab, modelo).strip()

        # 4) Nível Estático (NE) e Nível Dinâmico (ND)
        ne_txt = fmt_num_br(proj.get('ne_m'))
        nd_txt = fmt_num_br(proj.get('nd_m'))
        if ne_txt is not None:
            self.TxtEletrodoPNE.Text = ne_txt
        if nd_txt is not None:
            self.TxtEletrodoPND.Text = nd_txt

        # 5) Corrente Nominal -> campo Corrente (A) em Dados da Bomba + Inversor
        self._json_extras = {}
        corr_raw = carga.get('correnteNominal')
        if corr_raw is None:
            corr_raw = carga.get('correnteNominalA')
        corr_txt = fmt_num_br(corr_raw, 2)
        if corr_txt is not None and 'Corrente' in self.campos and not self.campos['Corrente'].IsReadOnly:
            self.campos['Corrente'].Text = corr_txt

        # 5b) Demais parâmetros elétricos e do poço (preenchidos nos campos de Dados da Bomba)
        fp_raw = carga.get('fp')
        fp_val = None
        if fp_raw is not None and fp_raw != u'':
            try:
                fp_num = float(fp_raw)
                fp_val = fp_num / 100.0 if fp_num > 1.0 else fp_num
            except Exception:
                fp_val = None
        fp_txt = fmt_num_br(fp_val, 2)
        if fp_txt is not None and 'FatorPotencia' in self.campos and not self.campos['FatorPotencia'].IsReadOnly:
            self.campos['FatorPotencia'].Text = fp_txt

        rend_txt = fmt_num_br(carga.get('rendimento'), 1)
        if rend_txt is not None and 'Rendimento' in self.campos and not self.campos['Rendimento'].IsReadOnly:
            self.campos['Rendimento'].Text = rend_txt

        prof_val = proj.get('profundidade_bomba_m')
        if prof_val is None and proj.get('nd_m') is not None:
            try:
                prof_val = float(proj.get('nd_m')) + 10.0
            except Exception:
                prof_val = None
        prof_txt = fmt_num_br(prof_val)
        if prof_txt is not None and 'Profundidade' in self.campos and not self.campos['Profundidade'].IsReadOnly:
            self.campos['Profundidade'].Text = prof_txt

        # 6) Cabo dimensionado (Phase-Pump) para lançamento em eletrodutos
        self._cabo_json = extrair_cabo_json(dados, carga)
        self._atualizar_status_cabo_json()

        # 6b) Dimensionamento de Quadros Metálicos (Drive Solar e/ou QPBB)
        self._quadros_json_itens = extrair_quadros_json(dados)
        self._atualizar_painel_quadro_json()

        # 7) Só seleciona Quadro Metálico no QCB quando o inversor do JSON for Drive Solar (não Híbrido)
        inv_json = dados.get('inversor') or {}
        inv_tipo = to_text(inv_json.get('tipo') or u'').lower()
        rede_txt = to_text(proj.get('rede') or u'').lower()
        eh_solar_json = any(k in rede_txt for k in (u'fotovolta', u'solar', u'inversor'))
        tem_qpbb = any(q.get('tipo') == 'qpbb' for q in (self._quadros_json_itens or []))
        if hasattr(self, 'CmbQuadroMarca'):
            if inv_tipo == 'drive-solar' or (eh_solar_json and not tem_qpbb):
                self.selecionar_marca_quadro(u'Quadro Metálico (Inversor Solar)')
            elif tem_qpbb and self._eh_quadro_inversor_selecionado():
                self.CmbQuadroMarca.SelectedIndex = 0

        self.atualizar_campos()
        self.atualizar_previa_eletrodos()
        if corr_txt is not None and hasattr(self, 'TxtCorrenteInversor'):
            self.TxtCorrenteInversor.Text = corr_txt
        inv_json = dados.get('inversor') or {}
        inv_mod_json = to_text(inv_json.get('modelo') or u'').strip()
        if inv_mod_json and hasattr(self, 'CmbInversorFabricante') and hasattr(self, 'CmbInversorDeye'):
            for idx_d, d_item in enumerate(CATALOGO_DEYE_HIBRIDO):
                if d_item['modelo'].lower() == inv_mod_json.lower():
                    self.CmbInversorFabricante.SelectedIndex = 2
                    self.CmbInversorDeye.SelectedIndex = idx_d
                    break
        self.atualizar_inversor()

        if not silencioso and self.element is not None:
            salvar_cache_json_sessao(self.element, dados)

        if silencioso:
            return

        resumo = [u'Dados importados com sucesso!']
        if inv_mod_json:
            inv_fab_json = to_text(inv_json.get('fabricante') or u'').strip()
            resumo.append(u'• Inversor: {} {}'.format(inv_fab_json, inv_mod_json).strip())
        if modelo:
            resumo.append(u'• Modelo: {} {}'.format(fab, modelo))
        if corr_txt is not None:
            resumo.append(u'• Corrente_Datasheet: {} A'.format(corr_txt))
        if fp_txt is not None:
            resumo.append(u'• FP_Fator de Potência: {} %'.format(fp_txt))
        if rend_txt is not None:
            resumo.append(u'• Rendimento: {} %'.format(rend_txt))
        if prof_txt is not None:
            resumo.append(u'• Profundidade da bomba: {} m'.format(prof_txt))
        if ne_txt is not None and nd_txt is not None:
            resumo.append(u'• Níveis do poço: NE = {} m | ND = {} m'.format(ne_txt, nd_txt))
        if self._cabo_json is not None:
            c_txt = self._cabo_json['descricao']
            if self._cabo_json['tipo']:
                c_txt = u'{} ({})'.format(c_txt, self._cabo_json['tipo'])
            resumo.append(u'• Cabo dimensionado: {} (use "Lançar cabo no eletroduto")'.format(c_txt))
        for qj in (getattr(self, '_quadros_json_itens', None) or []):
            resumo.append(u'• {}'.format(qj['titulo']))
        resumo.append(u'\nConfira os campos e clique em "Gravar Todos" (ou "Gravar dados").')
        forms.alert(u'\n'.join(resumo), title=u'Importar JSON')

    def _quadro_json_selecionado(self):
        if getattr(self, 'pedir_lancar_quadro_tipo', None) == 'qpbb' and getattr(self, '_qpbb_json_item', None) is not None:
            return self._qpbb_json_item
        drive_itens = [it for it in (getattr(self, '_quadros_json_itens', None) or []) if it.get('tipo') == 'drive']
        if not drive_itens or not hasattr(self, 'CmbQuadroJsonAlvo'):
            return None
        idx = self.CmbQuadroJsonAlvo.SelectedIndex
        if 0 <= idx < len(drive_itens):
            return drive_itens[idx]
        return drive_itens[0]

    def qpbb_atual(self):
        if not getattr(self, 'quadros', None) or not hasattr(self, 'CmbQpbb'):
            return None
        idx = self.CmbQpbb.SelectedIndex
        if 0 <= idx < len(self.quadros):
            return self.quadros[idx]
        return None

    def atualizar_qpbb(self):
        if not hasattr(self, 'TxtQpbbAtual') or not hasattr(self, 'TxtQpbbNovo'):
            return
        qpbb = self.qpbb_atual()
        if qpbb is None:
            self.TxtQpbbAtual.Text = SEM_VALOR
        else:
            p_desc, _ = localizar_descricao(qpbb, False)
            if p_desc is None:
                self.TxtQpbbAtual.Text = u'(parâmetro não existe)'
            else:
                self.TxtQpbbAtual.Text = to_text(p_desc.AsString()) or u'(vazio)'
        item = getattr(self, '_qpbb_json_item', None)
        if item is not None:
            self.TxtQpbbNovo.Text = item['descricao']
            if hasattr(self, 'TxtQpbbModelo') and not to_text(self.TxtQpbbModelo.Text).strip():
                self.TxtQpbbModelo.Text = item.get('modelo') or u'QPBB - Quadro de Proteção CC'
        self.atualizar_status_aba_qpbb()

    def atualizar_status_aba_qpbb(self):
        if not hasattr(self, 'TabQPBB') or not hasattr(self, 'TxtQpbbAtual') or not hasattr(self, 'TxtQpbbNovo'):
            return
        atual = to_text(self.TxtQpbbAtual.Text).strip()
        novo = to_text(self.TxtQpbbNovo.Text).strip()
        salvo = bool(novo) and atual == novo and atual not in (u'', u'(vazio)', u'(parâmetro não existe)', SEM_VALOR)
        self.TabQPBB.Header = u'QPBB (Baterias) ✓' if salvo else u'QPBB (Baterias) ●'

    def _atualizar_painel_quadro_json(self):
        if not hasattr(self, 'BrdQuadroJsonDim'):
            return
        itens = getattr(self, '_quadros_json_itens', None) or []
        drive_itens = [it for it in itens if it.get('tipo') == 'drive']
        qpbb_itens = [it for it in itens if it.get('tipo') == 'qpbb']
        tem_quadros = bool(getattr(self, 'quadros', None))

        if drive_itens:
            self.CmbQuadroJsonAlvo.ItemsSource = [it['titulo'] for it in drive_itens]
            self.CmbQuadroJsonAlvo.SelectedIndex = 0
            self.BtnAplicarDimQuadro.IsEnabled = tem_quadros
            self.BrdQuadroJsonDim.Visibility = Visibility.Visible
            self._quadro_json_alvo_mudou()
        else:
            self.BrdQuadroJsonDim.Visibility = Visibility.Collapsed

        if qpbb_itens:
            self._qpbb_json_item = qpbb_itens[0]
            if hasattr(self, 'TabQPBB'):
                self.TabQPBB.Visibility = Visibility.Visible
            if hasattr(self, 'TxtGrpQuadroTitulo'):
                self.TxtGrpQuadroTitulo.Text = u'Quadros (QCB / QPBB)'
            if hasattr(self, 'TxtQpbbJsonDim'):
                self.TxtQpbbJsonDim.Text = self._qpbb_json_item['titulo']
            if hasattr(self, 'TxtQpbbModelo'):
                self.TxtQpbbModelo.Text = self._qpbb_json_item.get('modelo') or u'QPBB - Quadro de Proteção CC'
            if hasattr(self, 'BtnAplicarDimQpbb'):
                self.BtnAplicarDimQpbb.IsEnabled = tem_quadros
            if hasattr(self, 'BtnGravarQpbb'):
                self.BtnGravarQpbb.IsEnabled = tem_quadros
            self.atualizar_qpbb()
            if getattr(self, '_selecionar_qpbb_id_inicial', None) is not None and hasattr(self, 'TabsQuadros'):
                self.TabsQuadros.SelectedItem = self.TabQPBB
        else:
            self._qpbb_json_item = None
            if hasattr(self, 'TabQPBB'):
                self.TabQPBB.Visibility = Visibility.Collapsed
            if hasattr(self, 'TxtGrpQuadroTitulo'):
                self.TxtGrpQuadroTitulo.Text = u'Quadro de comando (QCB)'
            if hasattr(self, 'TabsQuadros') and hasattr(self, 'TabQCB'):
                self.TabsQuadros.SelectedItem = self.TabQCB

    def _quadro_json_alvo_mudou(self):
        alvo = self._quadro_json_selecionado()
        if alvo is None:
            return
        self.BtnAplicarDimQuadro.IsEnabled = bool(getattr(self, 'quadros', None))
        if alvo.get('tipo') == 'drive':
            self.selecionar_marca_quadro(u'Quadro Metálico (Inversor Solar)')
        self.gerar_textos()

    def aplicar_dim_quadro_click(self, sender, e):
        alvo = self._quadro_json_selecionado()
        quadro = self.quadro_atual()
        if alvo is None:
            forms.alert(u'Importe um JSON com dimensões de quadro metálico primeiro.', title=u'Aviso')
            return
        if quadro is None:
            forms.alert(u'Nenhum quadro selecionado. Use "Lançar quadro..." para inserir um novo.', title=u'Aviso')
            return
        try:
            avisos = ajustar_dimensoes_quadro(
                quadro, alvo['altura_mm'], alvo['largura_mm'], alvo['profundidade_mm'])
        except Exception as ex:
            forms.alert(u'Erro ao ajustar dimensões do quadro:\n{}'.format(erro_amigavel(ex)), title=u'Erro')
            return
        self.gerar_textos(forcar=True)
        self.atualizar_quadro()
        msg = u'Dimensões do quadro atualizadas para {} × {} × {} mm.'.format(
            alvo['altura_mm'], alvo['largura_mm'], alvo['profundidade_mm'])
        if avisos:
            msg += u'\n\nAvisos do Revit:\n' + u'\n'.join(avisos)
        forms.alert(msg, title=u'Quadro atualizado')

    def aplicar_dim_qpbb_click(self, sender, e):
        alvo = getattr(self, '_qpbb_json_item', None)
        qpbb = self.qpbb_atual()
        if alvo is None:
            forms.alert(u'Importe um JSON híbrido com QPBB primeiro.', title=u'Aviso')
            return
        if qpbb is None:
            forms.alert(u'Nenhum QPBB selecionado. Use "Lançar QPBB..." para inserir um novo.', title=u'Aviso')
            return
        desc = to_text(self.TxtQpbbNovo.Text).strip() or alvo['descricao']
        mod = to_text(self.TxtQpbbModelo.Text).strip() or alvo.get('modelo')
        try:
            avisos = ajustar_dimensoes_quadro(
                qpbb,
                alvo['altura_mm'],
                alvo['largura_mm'],
                alvo['profundidade_mm'],
                descricao=desc,
                modelo=mod,
            )
        except Exception as ex:
            forms.alert(u'Erro ao ajustar dimensões do QPBB:\n{}'.format(erro_amigavel(ex)), title=u'Erro')
            return
        self.atualizar_qpbb()
        msg = u'QPBB atualizado para {} × {} × {} mm (dimensões, Descrição do Material e Modelo gravados).'.format(
            alvo['altura_mm'], alvo['largura_mm'], alvo['profundidade_mm'])
        if avisos:
            msg += u'\n\nAvisos do Revit:\n' + u'\n'.join(avisos)
        forms.alert(msg, title=u'QPBB atualizado')

    def gravar_qpbb_click(self, sender, e):
        qpbb = self.qpbb_atual()
        if qpbb is None:
            forms.alert(u'Nenhum QPBB selecionado.', title=u'Aviso')
            return
        desc = to_text(self.TxtQpbbNovo.Text).strip()
        mod = to_text(self.TxtQpbbModelo.Text).strip()
        if not desc:
            forms.alert(u'Informe a descrição do QPBB antes de gravar.', title=u'Aviso')
            return
        try:
            avisos = gravar_descricao(
                qpbb,
                desc,
                False,
                u'QPBB',
                marca=mod or None,
                usar_modelo=True,
            )
        except Exception as ex:
            forms.alert(u'Erro ao gravar QPBB:\n{}'.format(erro_amigavel(ex)), title=u'Erro')
            return
        self.atualizar_qpbb()
        msg = u'Descrição do Material e Modelo gravados no QPBB.'
        if avisos:
            msg += u'\n\nAvisos do Revit:\n' + u'\n'.join(avisos)
        forms.alert(msg, title=u'QPBB gravado')

    def lancar_quadro_click(self, sender, e):
        alvo = self._quadro_json_selecionado()
        if alvo is None:
            forms.alert(u'Importe um JSON com dimensões de quadro metálico primeiro.', title=u'Aviso')
            return
        self.pedir_lancar_quadro_tipo = 'drive'
        self.pedir_lancar_quadro = True
        self.Close()

    def lancar_qpbb_click(self, sender, e):
        if getattr(self, '_qpbb_json_item', None) is None:
            forms.alert(u'Importe um JSON híbrido com QPBB primeiro.', title=u'Aviso')
            return
        self.pedir_lancar_quadro_tipo = 'qpbb'
        self.pedir_lancar_quadro = True
        self.Close()

    def _atualizar_status_cabo_json(self):
        cabo = getattr(self, '_cabo_json', None)
        if not hasattr(self, 'BtnLancarCaboEletroduto'):
            return
        if cabo is None:
            self.BtnLancarCaboEletroduto.IsEnabled = False
            self.ChkRedeEletrodutos.IsEnabled = False
            self.TxtCaboJsonStatus.Text = u'Importe um JSON do Phase-Pump com cabo dimensionado'
            self.TxtCaboJsonStatus.Foreground = COR_DICA
        else:
            self.BtnLancarCaboEletroduto.IsEnabled = True
            self.ChkRedeEletrodutos.IsEnabled = True
            param_nome = _nomes_param_secao_fase_a(cabo['secao'])[0]
            partes = [u'{} -> {} ({})'.format(cabo['descricao'], param_nome, cabo['qtd'])]
            if cabo['tipo']:
                partes.append(cabo['tipo'])
            if cabo.get('comprimento_m') is not None:
                try:
                    partes.append(u'{:.2f} m'.format(float(cabo['comprimento_m'])).replace(u'.', u','))
                except Exception:
                    pass
            if cabo.get('queda_tensao_pct') is not None:
                try:
                    partes.append(u'ΔV: {:.2f}%'.format(float(cabo['queda_tensao_pct'])).replace(u'.', u','))
                except Exception:
                    pass
            self.TxtCaboJsonStatus.Text = u'  |  '.join(partes)
            self.TxtCaboJsonStatus.Foreground = brush('#1E7B4A')

    def lancar_cabo_eletroduto_click(self, sender, e):
        cabo = getattr(self, '_cabo_json', None)
        if cabo is None:
            forms.alert(u'Importe primeiro um arquivo .json do Phase-Pump com o cabo dimensionado.',
                        title=NOME_FERRAMENTA)
            return
        # Fecha o ShowDialog() antes de chamar PickObjects para evitar conflito com o loop modal do Revit
        self.pedir_eletrodutos = True
        self.Close()

    def dado_mudou(self, sender, e):
        if not self.carregando:
            self.atualizar_campos()

    def atualizar_campos(self):
        """Destaca o que está sem valor e refaz os textos automáticos."""
        algum = False
        for chave, ctrl in self.campos.items():
            vazio = sem_valor(self.valor_campo(chave))
            algum = algum or vazio
            self.pintar(ctrl, vazio, self.motivo_bloqueio(self.info[chave][0]) is not None)
        fase_vazia = sem_valor(self.valor_campo('Fase'))
        algum = algum or fase_vazia
        self.BrdFase.BorderBrush = BORDA_SEM_VALOR if fase_vazia else Brushes.Transparent
        if not self.fase_lista:
            self.pintar(self.TxtFase, fase_vazia, self.motivo_bloqueio(self.info['Fase'][0]) is not None)
        self.BrdSemValor.Visibility = Visibility.Visible if algum else Visibility.Collapsed
        self.gerar_textos()
        self.atualizar_inversor()
        quadro = self.quadro_atual()
        if quadro is not None:
            if not self._eh_quadro_inversor_selecionado():
                marca_atual = self.valor_marca_quadro()
                if not marca_atual or marca_atual in (u'REF.: EBARA BMS', u'REF.: EBARA STS'):
                    self.selecionar_marca_quadro(self.marca_sugerida_quadro())

    def pintar(self, ctrl, vazio, bloqueado):
        if vazio:
            ctrl.Background = BG_SEM_VALOR
            ctrl.BorderBrush = BORDA_SEM_VALOR
        elif bloqueado:
            ctrl.Background = BG_BLOQUEADO
            ctrl.ClearValue(Control.BorderBrushProperty)
        else:      # devolve ao estilo (borda azul com foco)
            ctrl.ClearValue(Control.BackgroundProperty)
            ctrl.ClearValue(Control.BorderBrushProperty)

    def mostrar_destino_dados(self):
        no_tipo = [info[2] for info in self.info.values() if info[0] is not None and info[1]]
        if no_tipo:
            self.TxtDadosDestino.Text = u'{} no tipo: vale para {} bomba(s) deste tipo. O resto só nesta bomba.'.format(
                u', '.join(sorted(no_tipo)), contar_instancias_do_tipo(self.element))
        else:
            self.TxtDadosDestino.Text = u'Grava na instância: vale só para esta bomba.'

    def nome_fase(self, raw):
        if raw == u'3':
            return u'Trifásico'
        if raw == u'1':
            return u'Monofásica'
        return raw or u'Indefinida'

    def fase_do_quadro(self, raw, fase):
        if u'3' in raw or u'tri' in fase.lower():
            return u'Trifásico'
        if u'1' in raw or u'mono' in fase.lower():
            return u'Monofásico'
        if u'2' in raw or u'bi' in fase.lower():
            return u'Bifásico'
        return fase

    def info_distancia_quadro(self):
        """Retorna (dist_metros, eh_distante) ou (None, False)."""
        quadro = self.quadro_atual()
        el_bomba = getattr(self, 'element', None)
        if quadro is None or el_bomba is None:
            return None, False
        d = calcular_distancia_metros(el_bomba, quadro)
        if d is None:
            return None, False
        return d, (d > 200.0)

    def _dimensoes_quadro_mm(self, quadro):
        """Lê ALTURA, LARGURA e PROFUNDIDADE (em mm) do quadro selecionado (instância ou tipo)."""
        if quadro is None:
            return None
        tipo = doc.GetElement(quadro.GetTypeId())
        dims = []
        for nome_p in (u'ALTURA', u'LARGURA', u'PROFUNDIDADE'):
            val_mm = None
            for holder in (quadro, tipo):
                if holder is None:
                    continue
                p = holder.LookupParameter(nome_p)
                if p is None:
                    for cand in holder.Parameters:
                        try:
                            if to_text(cand.Definition.Name).strip().upper() == nome_p:
                                p = cand
                                break
                        except Exception:
                            continue
                if p is not None and p.HasValue and p.StorageType == DB.StorageType.Double:
                    val_mm = int(round(p.AsDouble() * 304.8))
                    break
            if val_mm is None or val_mm <= 0:
                return None
            dims.append(val_mm)
        return tuple(dims)

    def _eh_quadro_inversor_selecionado(self):
        sel = self.CmbQuadroMarca.SelectedItem
        txt_sel = to_text(sel.Content if hasattr(sel, 'Content') else sel).strip()
        return txt_sel == u'Quadro Metálico (Inversor Solar)'

    def gerar_textos(self, forcar=False):
        """Refaz as descrições; o texto editado à mão só é trocado ao mudar de bomba."""
        raw = self.valor_campo('Fase')
        if raw == SEM_VALOR:
            raw = u''
        fase = self.nome_fase(raw)
        tensao = self.valor_campo('Tensao') or SEM_VALOR
        potencia = self.valor_campo('Potencia') or SEM_VALOR
        vazao = self.valor_campo('Vazao') or SEM_VALOR
        mca = self.valor_campo('MCA') or SEM_VALOR
        bomba = u'Motobomba Centrífuga Submersa, {}, {} V, {} CV, {} m³/h @ {} mca'.format(
            fase, tensao, potencia, vazao, mca)

        alvo_json = self._quadro_json_selecionado() if hasattr(self, '_quadro_json_selecionado') else None
        if self._eh_quadro_inversor_selecionado():
            dims = self._dimensoes_quadro_mm(self.quadro_atual())
            if dims:
                dim_txt = u'{} × {} × {}'.format(dims[0], dims[1], dims[2])
            elif alvo_json is not None and alvo_json.get('tipo') == 'drive':
                dim_txt = u'{} × {} × {}'.format(
                    alvo_json['altura_mm'], alvo_json['largura_mm'], alvo_json['profundidade_mm'])
            else:
                dim_txt = u'500 × 400 × 200'
            quadro = (
                u'Quadro de Comando para Inversor Solar, metálico, de sobrepor, '
                u'dimensões mínimas de {} mm, grau de proteção IP54 ou superior, completo com placa de montagem'
            ).format(dim_txt)
        else:
            fase_q = self.fase_do_quadro(raw, fase)
            dist_m, eh_distante = self.info_distancia_quadro()
            sufixo_rele = u' com Relé de Subcarga' if eh_distante else u' com Relé de Nível'

            quadro = u'Quadro de Comando de Bomba {} CV {} V {}{}'.format(
                potencia, tensao, fase_q, sufixo_rele)

        if forcar or self.TxtBombaNovo.Text == self.gerado_bomba:
            self.TxtBombaNovo.Text = bomba
        if forcar or self.TxtQuadroNovo.Text == self.gerado_quadro:
            self.TxtQuadroNovo.Text = quadro
        self.gerado_bomba = bomba
        self.gerado_quadro = quadro

    def carregar_quadros(self, selecionar_id=None, selecionar_qpbb_id=None):
        lista = coletar_quadros_projeto()
        self.quadros = [q[1] for q in lista]
        self.quadros_nomes = [q[0] for q in lista]
        self.CmbQuadros.ItemsSource = self.quadros_nomes
        if hasattr(self, 'CmbQpbb'):
            self.CmbQpbb.ItemsSource = self.quadros_nomes
        if not lista:
            motivo = u'Nenhum quadro compatível no projeto.'
            for ctrl in (self.CmbQuadros, self.BtnZoomQuadro, self.TxtQuadroNovo,
                         self.BtnGravarQuadro, self.CmbQuadroMarca, self.BtnGravarEletrodos):
                ctrl.IsEnabled = False
            self.TxtQuadroDestino.Visibility = Visibility.Visible   # aviso importante
            self.BtnGravarTodos.Content = u'Gravar Todos (Dados + Bomba)'
            self.TxtQuadroAtual.Text = SEM_VALOR
            self.TxtQuadroDestino.Text = motivo
            return
        for ctrl in (self.CmbQuadros, self.BtnZoomQuadro, self.TxtQuadroNovo,
                     self.BtnGravarQuadro, self.CmbQuadroMarca, self.BtnGravarEletrodos):
            ctrl.IsEnabled = True
        self.BtnGravarTodos.Content = u'Gravar Todos (Dados + Bomba + Quadro)'

        if hasattr(self, 'CmbQpbb'):
            idx_qpbb = None
            if selecionar_qpbb_id is not None:
                for i, q in enumerate(self.quadros):
                    if q.Id == selecionar_qpbb_id:
                        idx_qpbb = i
                        break
            if idx_qpbb is None:
                for i, nome_q in enumerate(self.quadros_nomes):
                    if u'qpbb' in nome_q.lower():
                        idx_qpbb = i
                        break
            self.CmbQpbb.SelectedIndex = idx_qpbb if idx_qpbb is not None else 0

        if selecionar_id is not None:
            for i, q in enumerate(self.quadros):
                if q.Id == selecionar_id:
                    self.CmbQuadros.SelectedIndex = i
                    self.atualizar_quadro()
                    return
        self._selecionar_quadro_para_bomba()
        self.atualizar_quadro()

    def _selecionar_quadro_para_bomba(self):
        """Seleciona automaticamente o QCB conectado à bomba ou associado via parâmetro."""
        if not getattr(self, 'quadros', None):
            return
        indice = None
        qid_circ = quadro_conectado_bomba(self.element)
        if qid_circ is not None:
            for i, q in enumerate(self.quadros):
                if q.Id == qid_circ:
                    indice = i
                    break
        if indice is None and self.element is not None:
            id_bomba = identificacao_bomba_para_qcb(self.element)
            for i, q in enumerate(self.quadros):
                try:
                    p_assoc = q.LookupParameter(PARAM_BOMBA_ASSOC)
                    if p_assoc and p_assoc.HasValue and to_text(p_assoc.AsString()).strip() == id_bomba:
                        indice = i
                        break
                except Exception:
                    pass
        if indice is None:
            indice = 0
            for i, nome in enumerate(getattr(self, 'quadros_nomes', [])):
                if u'qcb' in nome.lower() or u'bomba' in nome.lower():
                    indice = i
                    break
        self.CmbQuadros.SelectedIndex = indice

    def carregar_inversores(self):
        if not hasattr(self, 'CmbInversores'):
            return
        lista = coletar_inversores_projeto()
        self.inversores = [inv[1] for inv in lista]
        self.CmbInversores.ItemsSource = [inv[0] for inv in lista]
        if not lista:
            for ctrl in (self.CmbInversores, self.BtnZoomInversor, self.TxtInversorNovo,
                         self.TxtInversorModelo, self.BtnGravarInversor):
                ctrl.IsEnabled = False
            self.TxtInversorAtual.Text = SEM_VALOR
            self.TxtInversorDestino.Visibility = Visibility.Visible
            self.TxtInversorDestino.Text = u'Nenhum inversor encontrado no projeto (use "Inversor" no nome da família).'
            self.atualizar_inversor()
            return
        for ctrl in (self.CmbInversores, self.BtnZoomInversor, self.TxtInversorNovo,
                     self.TxtInversorModelo, self.BtnGravarInversor):
            ctrl.IsEnabled = True
        self.CmbInversores.SelectedIndex = 0
        self._auto_fabricante_por_elemento(self.inversor_atual())
        self.atualizar_inversor()

    def inversor_selecao_mudou(self, sender, e):
        self._auto_fabricante_por_elemento(self.inversor_atual())
        self.atualizar_inversor()

    def _auto_fabricante_por_elemento(self, inv):
        if inv is None or not hasattr(self, 'CmbInversorFabricante'):
            return
        nome = nome_elemento(inv).lower()
        t_el = doc.GetElement(inv.GetTypeId())
        fam = to_text(getattr(t_el, 'FamilyName', u'')).lower() if t_el else u''
        tudo = u'{} {}'.format(nome, fam)
        if u'deye' in tudo or u'híbrido' in tudo or u'hibrido' in tudo or u'sg05' in tudo or u'sg06' in tudo or u'sg01' in tudo:
            self.CmbInversorFabricante.SelectedIndex = 2
        elif u'invt' in tudo or u'gd100' in tudo:
            self.CmbInversorFabricante.SelectedIndex = 1
        elif u'weg' in tudo or u'cfw' in tudo:
            self.CmbInversorFabricante.SelectedIndex = 0

    def _fabricante_inversor_atual(self):
        if not hasattr(self, 'CmbInversorFabricante'):
            return u'WEG CFW500'
        sel = self.CmbInversorFabricante.SelectedItem
        return to_text(sel.Content if hasattr(sel, 'Content') else sel).strip() or u'WEG CFW500'

    def _fases_saida_bomba(self):
        raw = self.valor_campo('Fase')
        fase = self.nome_fase(raw).lower()
        if raw == u'1' or u'mono' in fase:
            return 1
        return 3

    def inversor_atual(self):
        if not getattr(self, 'inversores', None):
            return None
        i = self.CmbInversores.SelectedIndex
        return self.inversores[i] if 0 <= i < len(self.inversores) else None

    def atualizar_inversor(self):
        if not hasattr(self, 'TxtInversorCalc'):
            return
        inv = self.inversor_atual()
        if inv is not None:
            self.mostrar_destino(inv, True, self.TxtInversorAtual, self.TxtInversorDestino, u'inversor(es)')
        corr_txt = to_text(self.TxtCorrenteInversor.Text).strip()
        tensao_txt = self.valor_campo('Tensao')
        fab = self._fabricante_inversor_atual()
        eh_deye = u'Deye' in fab

        if hasattr(self, 'PnlInversorCorrente'):
            self.PnlInversorCorrente.Visibility = Visibility.Collapsed if eh_deye else Visibility.Visible
        if hasattr(self, 'PnlInversorDeye'):
            self.PnlInversorDeye.Visibility = Visibility.Visible if eh_deye else Visibility.Collapsed

        if eh_deye:
            idx_d = self.CmbInversorDeye.SelectedIndex if hasattr(self, 'CmbInversorDeye') else 0
            if not (0 <= idx_d < len(CATALOGO_DEYE_HIBRIDO)):
                idx_d = 0
            d_sel = CATALOGO_DEYE_HIBRIDO[idx_d]
            if hasattr(self, 'LblInversorModelo'):
                self.LblInversorModelo.Text = u'Modelo (REF.: Deye):'
            self.TxtInversorCalc.Text = (
                u'{} kW • {} • {} • Bateria {} Vcc • {}'
                .format(d_sel['pot_kw'], d_sel['rede_ca'], d_sel['mppts'], d_sel['bat_v'], d_sel['ip'])
            )
            self.TxtInversorCalc.Foreground = brush('#1E5F4A')
            self.TxtInversorNovo.Text = (
                u'Inversor Solar Híbrido, {} kW, {}'
                .format(d_sel['pot_kw'], d_sel['rede_ca'])
            )
            self.TxtInversorModelo.Text = u'REF.: Deye {}'.format(d_sel['modelo'])
            return

        if u'INVT' in fab:
            if hasattr(self, 'LblInversorModelo'):
                self.LblInversorModelo.Text = u'Modelo (REF.: INVT):'
            fases = self._fases_saida_bomba()
            res, err = selecionar_inversor_invt(corr_txt, tensao_txt, fases_saida=fases)
            if err:
                self.TxtInversorCalc.Text = err
                self.TxtInversorCalc.Foreground = COR_DICA
                return
            c_inv = res['corrente_nominal_inversor_a']
            c_fmt = to_text(int(round(c_inv))) if abs(c_inv - round(c_inv)) < 1e-6 else u'{:.1f}'.format(c_inv).replace(u'.', u',')
            hp_fmt = to_text(int(round(res['hp']))) if abs(res['hp'] - round(res['hp'])) < 1e-6 else u'{:.1f}'.format(res['hp']).replace(u'.', u',')
            fase_curta = u'1Ø' if res['fases_saida'] == 1 else u'3Ø'
            saida_txt = u'Saída Monofásica' if res['fases_saida'] == 1 else u'Saída Trifásica'
            self.TxtInversorCalc.Text = (
                u'I_bomba = {:.2f} A ({})  →  {} ({} A, {} CV)  [{}]'
                .format(res['corrente_bomba_a'], fase_curta, res['modelo'], c_fmt, hp_fmt, res['status'])
                .replace(u'.', u',')
            )
            self.TxtInversorCalc.Foreground = brush('#1E5F4A')
            self.TxtInversorNovo.Text = (
                u'Inversor de Frequência para Bombeamento Solar, {} V, {}, {} A, IP20'
                .format(res['classe_tensao_v'], saida_txt, c_fmt)
            )
            self.TxtInversorModelo.Text = u'REF.: INVT GD100-PV'
            return

        if hasattr(self, 'LblInversorModelo'):
            self.LblInversorModelo.Text = u'Modelo (REF.: WEG):'
        res, err = selecionar_inversor_cfw500(corr_txt, tensao_txt)
        if err:
            self.TxtInversorCalc.Text = err
            self.TxtInversorCalc.Foreground = COR_DICA
            return
        c_inv = res['corrente_nominal_inversor_a']
        c_fmt = to_text(int(round(c_inv))) if abs(c_inv - round(c_inv)) < 1e-6 else u'{:.1f}'.format(c_inv).replace(u'.', u',')
        self.TxtInversorCalc.Text = (
            u'I_ref = {:.2f} A  →  {} ({} A, Carcaça {})  [{}]'
            .format(res['corrente_referencia_a'], res['modelo'], c_fmt, res['carcaca'], res['status'])
            .replace(u'.', u',')
        )
        self.TxtInversorCalc.Foreground = brush('#1E5F4A') if res['status'] == u'ATENDE' else brush('#9A5B00')
        self.TxtInversorNovo.Text = (
            u'Inversor de Frequência para Bombeamento Solar, {} V, Saída Trifásica, {} A, IP20'
            .format(res['classe_tensao_v'], c_fmt)
        )
        self.TxtInversorModelo.Text = u'REF.: WEG CFW500'

    def _montar_linhas_ficha_inversor(self):
        """Monta os blocos padronizados (Inversor + Geração FV + Banco de Baterias) para prancha."""
        fab = self._fabricante_inversor_atual()
        json_d = getattr(self, '_ultimo_json_dados', None) or {}
        inv_j = json_d.get('inversor') or {}
        gs = json_d.get('geracaoSolar') or {}
        bat = json_d.get('baterias') or {}
        corr_txt = to_text(self.TxtCorrenteInversor.Text).strip()
        tensao_txt = self.valor_campo('Tensao')

        def _fbr(v, dec=2):
            if v is None or v == u'':
                return u'—'
            try:
                fv = float(v)
                if abs(fv - round(fv)) < 1e-6:
                    return to_text(int(round(fv)))
                return (u'{:.' + to_text(dec) + u'f}').format(fv).replace(u'.', u',')
            except Exception:
                return to_text(v)

        blocos = []

        # 1) BLOCO: DIMENSIONAMENTO DO INVERSOR
        if u'Deye' in fab:
            idx_d = self.CmbInversorDeye.SelectedIndex if hasattr(self, 'CmbInversorDeye') else 0
            if not (0 <= idx_d < len(CATALOGO_DEYE_HIBRIDO)):
                idx_d = 0
            d_sel = CATALOGO_DEYE_HIBRIDO[idx_d]
            pot_kw = float(d_sel['pot_kw'])
            eh_tri = u'Trif' in d_sel['rede_ca']
            v_nom = 380.0 if eh_tri else 220.0
            i_out = (pot_kw * 1000.0) / ((1.7320508 * v_nom) if eh_tri else v_nom)
            faixa_mppt = u'200 - 650 Vcc' if eh_tri else u'150 - 425 Vcc'
            vmax_in = inv_j.get('tensaoMaxPvV') or (800 if eh_tri else 500)
            linhas_inv = [
                (u'Potência nominal', u'{} kW'.format(d_sel['pot_kw'])),
                (u'Tensão nominal de saída AC', d_sel['rede_ca']),
                (u'Frequência de saída', u'60 Hz'),
                (u'Corrente nominal de saída', u'{} A'.format(_fbr(i_out, 1))),
                (u'Faixa de tensão MPPT do arranjo fotovoltaico', faixa_mppt),
                (u'Máxima tensão de circuito aberto do arranjo fotovoltaico', u'{} Vcc'.format(_fbr(vmax_in, 0))),
                (u'Corrente máxima de entrada (MPPT)', d_sel['mppts']),
                (u'Tensão nominal da bateria', u'{} Vcc'.format(d_sel['bat_v'])),
                (u'Grau de proteção', d_sel['ip']),
                (u'Instalação', u'Externa / Abrigada'),
            ]
            rodape_inv = u'INVERSOR DEYE {} OU EQUIVALENTE TÉCNICO'.format(d_sel['modelo'])
        elif u'INVT' in fab:
            fases = self._fases_saida_bomba()
            res, err = selecionar_inversor_invt(corr_txt, tensao_txt, fases_saida=fases)
            if err:
                raise Exception(err)
            v_cls = int(res['classe_tensao_v'])
            c_inv = res['corrente_nominal_inversor_a']
            kw_val = res.get('kw') or (res['hp'] * 0.7355)
            saida_lbl = u'Monofásica, {} V'.format(v_cls) if res['fases_saida'] == 1 else u'Trifásica, {} V'.format(v_cls)
            faixa_cc = u'200 - 400 Vcc' if v_cls <= 240 else u'350 - 750 Vcc'
            vmax_cc = u'440 Vcc' if v_cls <= 240 else u'800 Vcc'
            linhas_inv = [
                (u'Potência nominal', u'{} kW'.format(_fbr(kw_val, 2))),
                (u'Tensão nominal de saída AC', saida_lbl),
                (u'Frequência de saída', u'60 Hz'),
                (u'Corrente nominal de saída', u'{} A'.format(_fbr(c_inv, 1))),
                (u'Faixa de tensão MPPT do arranjo fotovoltaico', faixa_cc),
                (u'Máxima tensão de circuito aberto do arranjo fotovoltaico', vmax_cc),
                (u'Corrente máxima de entrada', u'{} A'.format(_fbr(c_inv * 1.2, 1))),
                (u'Grau de proteção', u'IP20'),
                (u'Instalação', u'Interna ao quadro (IP54+)'),
            ]
            rodape_inv = u'INVERSOR INVT {} OU EQUIVALENTE TÉCNICO'.format(res['modelo'])
        else:
            res, err = selecionar_inversor_cfw500(corr_txt, tensao_txt)
            if err:
                raise Exception(err)
            v_cls = int(res['classe_tensao_v'])
            c_inv = res['corrente_nominal_inversor_a']
            pot_cv = valor_numero(self.valor_campo('Potencia'))
            kw_val = inv_j.get('potenciaNominalKw') or (pot_cv * 0.7355 if pot_cv else (c_inv * v_cls * 1.732 * 0.85 / 1000.0))
            faixa_cc = u'220 - 380 Vcc' if v_cls <= 240 else u'420 - 750 Vcc'
            vmax_cc = u'410 Vcc' if v_cls <= 240 else u'810 Vcc'
            linhas_inv = [
                (u'Potência nominal', u'{} kW'.format(_fbr(kw_val, 2))),
                (u'Tensão nominal de saída AC', u'Trifásica, {} V'.format(v_cls)),
                (u'Frequência de saída', u'60 Hz'),
                (u'Corrente nominal de saída', u'{} A'.format(_fbr(c_inv, 1))),
                (u'Faixa de tensão MPPT do arranjo fotovoltaico', faixa_cc),
                (u'Máxima tensão de circuito aberto do arranjo fotovoltaico', vmax_cc),
                (u'Corrente máxima de entrada', u'{} A'.format(_fbr(c_inv * 1.2, 1))),
                (u'Grau de proteção', u'IP20'),
                (u'Instalação', u'Interna ao quadro (IP54+)'),
            ]
            rodape_inv = u'INVERSOR WEG {} OU EQUIVALENTE TÉCNICO'.format(res['modelo'])

        blocos.append({
            'titulo': u'DIMENSIONAMENTO DO INVERSOR',
            'linhas': linhas_inv,
            'rodape': rodape_inv,
        })

        # 2) BLOCO: DADOS DA GERAÇÃO FOTOVOLTAICA (quando houver JSON com geracaoSolar)
        if isinstance(gs, dict) and gs.get('quantidadeModulos'):
            wp_u = gs.get('potenciaWp') or 0
            qtd_m = gs.get('quantidadeModulos') or 0
            pot_tot_wp = int(round(float(wp_u) * float(qtd_m))) if (wp_u and qtd_m) else 0
            linhas_fv = [
                (u'Dados do módulo fotovoltaico:', None),
                (u'Tipo de painel:', u'MONOCRIST.'),
                (u'Potência nominal (STC)', u'{} Wp'.format(_fbr(wp_u, 0))),
                (u'Tensão de circuito aberto do módulo (Voc STC)', u'{} V'.format(_fbr(gs.get('vocUnitV'), 2))),
                (u'Corrente de curto circuito (Isc STC)', u'{} A'.format(_fbr(gs.get('iscUnitA'), 2))),
                (u'Tensão de máxima potência do módulo (Vmp STC)', u'{} V'.format(_fbr(gs.get('vmpUnitV'), 2))),
                (u'Corrente de máxima potência do módulo (Imp STC)', u'{} A'.format(_fbr(gs.get('impUnitA'), 2))),
                (u'Comprimento do string (placas em série)', _fbr(gs.get('modulosPorString'), 0)),
                (u'Número de strings (placas em paralelo)', _fbr(gs.get('totalStrings'), 0)),
                (u'Quantidade total de placas', _fbr(qtd_m, 0)),
                (u'Potência total do gerador', u'{} Wp'.format(pot_tot_wp) if pot_tot_wp else u'{} kWp'.format(_fbr(gs.get('potenciaTotalKwp'), 2))),
                (u'Tensão de circuito aberto do conjunto (Voc) por MPPT', u'{} V'.format(_fbr(gs.get('vocStcV'), 2))),
                (u'Corrente do circuito do conjunto (Isc) por MPPT', u'{} A'.format(_fbr(gs.get('iscTotalA'), 2))),
                (u'Tensão de máxima potência do conjunto (Vmp) por MPPT', u'{} V'.format(_fbr(gs.get('vmpTotalV'), 2))),
            ]
            mod_fv = to_text(gs.get('modeloModulo') or u'MÓDULO FOTOVOLTAICO {} Wp'.format(_fbr(wp_u, 0))).strip()
            blocos.append({
                'titulo': u'DADOS DA GERAÇÃO FOTOVOLTAICA',
                'linhas': linhas_fv,
                'rodape': u'PAINEL SOLAR {} OU EQUIVALENTE TÉCNICO'.format(mod_fv),
            })

        # 3) BLOCO: DIMENSIONAMENTO DO BANCO DE BATERIAS (quando houver JSON híbrido com baterias)
        if isinstance(bat, dict) and bat.get('quantidadeUnidades'):
            dod = bat.get('dodPercentual') or 80
            linhas_bat = [
                (u'Autonomia do sistema (dias sem sol)', _fbr(bat.get('autonomiaGarantidaDias'), 1)),
                (u'Profundidade da descarga no final da autonomia (DoD) (%)', _fbr(dod, 0)),
                (u'Capacidade de cada bateria (Ah)', u'{} Ah'.format(_fbr(bat.get('capacidadeUnitariaAh'), 0))),
                (u'Tensão de cada bateria', u'{} V'.format(_fbr(bat.get('tensaoBateriaV'), 0))),
                (u'Tensão do banco de baterias', u'{} V'.format(_fbr(bat.get('tensaoNominalBancoVcc'), 0))),
                (u'Número de baterias em paralelo', _fbr(bat.get('quantidadeUnidades'), 0)),
                (u'Número de baterias em série', u'1'),
                (u'Capacidade do banco projetado (Ah)', u'{} Ah'.format(_fbr(bat.get('capacidadeNominalTotalAh'), 0))),
                (u'Energia nominal / útil (kWh)', u'{} / {} kWh'.format(
                    _fbr(bat.get('capacidadeNominalTotalKwh'), 2),
                    _fbr(bat.get('capacidadeUtilKwh'), 2),
                )),
            ]
            mod_bat = to_text(bat.get('modeloBateria') or u'LiFePO4').strip()
            blocos.append({
                'titulo': u'DIMENSIONAMENTO DO BANCO DE BATERIAS',
                'linhas': linhas_bat,
                'rodape': u'BATERIA {} OU EQUIVALENTE TÉCNICO'.format(mod_bat),
            })

        return blocos

    def criar_ficha_inversor_click(self, sender, e):
        try:
            linhas = self._montar_linhas_ficha_inversor()
            nome_bomba = to_text(self.rotulos_base[self.indice]) if self.rotulos_base else u'Bomba'
            vista, criada, avisos = gerar_ficha_tecnica_inversor(nome_bomba, linhas)
        except Exception as ex:
            forms.alert(u'Não foi possível criar a Ficha Técnica do Inversor:\n{}'.format(erro_amigavel(ex)), title=u'Erro')
            return
        acao = u'criada' if criada else u'atualizada'
        msg = u'Vista de Desenho "{}" {} com sucesso.\nDeseja abri-la agora?'.format(vista.Name, acao)
        if avisos:
            msg += u'\n\nAvisos do Revit:\n' + u'\n'.join(avisos)
        if forms.alert(msg, title=u'Ficha Técnica do Inversor', yes=True, no=True):
            self.abrir_tabela_ao_fechar = vista
            self.Close()

    def quadro_atual(self):
        i = self.CmbQuadros.SelectedIndex
        return self.quadros[i] if 0 <= i < len(self.quadros) else None

    def mostrar_destino(self, el, preferir_tipo, txt_atual, txt_destino, palavra):
        """Valor atual e onde a gravação vai cair. Diz antes o que não vai funcionar."""
        p, no_tipo = localizar_descricao(el, preferir_tipo)
        txt_destino.Foreground = COR_DICA
        if p is None:
            txt_atual.Text = u'(parâmetro não existe)'
            txt_destino.Text = u'O parâmetro será criado como tipo ao gravar.'
            return
        txt_atual.Text = to_text(p.AsString()) or u'(vazio)'
        if p.IsReadOnly:
            txt_destino.Foreground = COR_ERRO
            txt_destino.Text = u'O parâmetro é somente leitura: não dá para gravar.'
        elif no_tipo:
            txt_destino.Text = u'Grava no tipo: vale para {} {} deste tipo.'.format(
                contar_instancias_do_tipo(el), palavra)
        else:
            txt_destino.Text = u'Grava na instância: vale só para este elemento.'

    def quadro_marca_mudou(self, sender, e):
        sel = self.CmbQuadroMarca.SelectedItem
        txt_sel = to_text(sel.Content if hasattr(sel, 'Content') else sel)
        if txt_sel == u'Outro':
            self.TxtQuadroMarcaOutro.Visibility = Visibility.Visible
        else:
            self.TxtQuadroMarcaOutro.Visibility = Visibility.Collapsed
        self.gerar_textos()

    def valor_marca_quadro(self):
        sel = self.CmbQuadroMarca.SelectedItem
        if sel is None:
            return u''
        txt_sel = to_text(sel.Content if hasattr(sel, 'Content') else sel).strip()
        if txt_sel == u'Quadro Metálico (Inversor Solar)':
            return u''
        if txt_sel == u'Outro':
            return to_text(self.TxtQuadroMarcaOutro.Text).strip()
        return txt_sel

    def atualizar_bomba(self):
        self.mostrar_destino(self.element, True, self.TxtBombaAtual, self.TxtBombaDestino, u'bomba(s)')
        p_modelo, _ = localizar_modelo(self.element, True)
        val = to_text(p_modelo.AsString()).strip() if p_modelo is not None and p_modelo.AsString() else u''
        if not val:
            p_marca, _ = localizar_marca(self.element, True)
            val = to_text(p_marca.AsString()).strip() if p_marca is not None and p_marca.AsString() else u''
        if val:
            self.TxtBombaMarca.Text = val

    def marca_sugerida_quadro(self):
        """Retorna 'Quadro Metálico (Inversor Solar)' se aplicável, ou EBARA BMS/STS/APS."""
        nome_q = to_text(self.CmbQuadros.SelectedItem).lower() if hasattr(self, 'CmbQuadros') else u''
        if any(k in nome_q for k in (u'inversor', u'metálico', u'metalico', u'solar', u'caixa')):
            return u'Quadro Metálico (Inversor Solar)'
        dados_json = getattr(self, '_ultimo_json_dados', None) or {}
        proj_json = dados_json.get('projeto') or {}
        rede_txt = to_text(proj_json.get('rede') or u'').lower()
        if any(k in rede_txt for k in (u'fotovolta', u'solar', u'inversor')):
            return u'Quadro Metálico (Inversor Solar)'
        raw = self.valor_campo('Fase')
        fase = self.nome_fase(raw)
        fase_q = self.fase_do_quadro(raw, fase)
        if u'tri' in fase_q.lower():
            raw_pot = to_text(self.valor_campo('Potencia')).strip().replace(u',', u'.')
            try:
                pot_cv = float(raw_pot) if raw_pot else 0.0
            except Exception:
                pot_cv = 0.0
            if pot_cv >= 8.0:
                return u'REF.: EBARA APS'
            return u'REF.: EBARA STS'
        return u'REF.: EBARA BMS'

    def selecionar_marca_quadro(self, valor):
        opcoes = [u'REF.: EBARA BMS', u'REF.: EBARA STS', u'REF.: EBARA APS', u'Quadro Metálico (Inversor Solar)']
        if valor in opcoes:
            for item in self.CmbQuadroMarca.Items:
                c = to_text(item.Content if hasattr(item, 'Content') else item)
                if c == valor:
                    self.CmbQuadroMarca.SelectedItem = item
                    break
            self.TxtQuadroMarcaOutro.Visibility = Visibility.Collapsed
            self.TxtQuadroMarcaOutro.Text = u''
        elif valor:
            for item in self.CmbQuadroMarca.Items:
                c = to_text(item.Content if hasattr(item, 'Content') else item)
                if c == u'Outro':
                    self.CmbQuadroMarca.SelectedItem = item
                    break
            self.TxtQuadroMarcaOutro.Visibility = Visibility.Visible
            self.TxtQuadroMarcaOutro.Text = valor
        else:
            sugerida = self.marca_sugerida_quadro()
            self.selecionar_marca_quadro(sugerida)

    def atualizar_rotulo_gravar_todos(self):
        if not getattr(self, 'quadros', None):
            self.BtnGravarTodos.Content = u'Gravar Todos (Dados + Bomba)'
            return
        tem_eletrodos = (
            bool(to_text(self.TxtEletrodoPNE.Text).strip())
            and bool(to_text(self.TxtEletrodoPND.Text).strip())
        )
        if tem_eletrodos:
            self.BtnGravarTodos.Content = u'Gravar Todos (Dados + Bomba + Quadro + Eletrodos)'
        else:
            self.BtnGravarTodos.Content = u'Gravar Todos (Dados + Bomba + Quadro)'

    def atualizar_quadro(self):
        quadro = self.quadro_atual()
        if quadro is not None:
            self.CmbQuadros.ToolTip = to_text(self.CmbQuadros.SelectedItem) or None
            self.mostrar_destino(quadro, False, self.TxtQuadroAtual, self.TxtQuadroDestino, u'quadro(s)')

            # Exibir distância
            dist_m, eh_distante = self.info_distancia_quadro()
            if dist_m is not None:
                classif = u'Distante (> 200m) → Relé de Subcarga' if eh_distante else u'Próxima (≤ 200m) → Relé de Nível'
                self.TxtDistanciaQuadro.Text = u'Distância da bomba: {:.1f} m ({})'.format(dist_m, classif)
                self.TxtDistanciaQuadro.Foreground = brush('#9A5B00') if eh_distante else brush('#1E5F4A')
                self.TxtDistanciaQuadro.FontWeight = FontWeights.SemiBold
                self.TxtDistanciaQuadro.Visibility = Visibility.Visible
            else:
                self.TxtDistanciaQuadro.Text = u'Distância não calculada (adotado: Próxima)'
                self.TxtDistanciaQuadro.Foreground = COR_DICA
                self.TxtDistanciaQuadro.FontWeight = FontWeights.Normal
                self.TxtDistanciaQuadro.Visibility = Visibility.Visible

            nome_q = to_text(self.CmbQuadros.SelectedItem).lower()
            eh_metalico = any(k in nome_q for k in (u'inversor', u'metálico', u'metalico', u'solar', u'caixa'))
            p_modelo, _ = localizar_modelo(quadro, False)
            val = to_text(p_modelo.AsString()).strip() if p_modelo and p_modelo.AsString() else u''
            if not val:
                p_marca, _ = localizar_marca(quadro, False)
                val = to_text(p_marca.AsString()).strip() if p_marca and p_marca.AsString() else u''
            if eh_metalico:
                self.selecionar_marca_quadro(u'Quadro Metálico (Inversor Solar)')
            elif val == u'REF.: EBARA APS':
                self.selecionar_marca_quadro(val)
            else:
                self.selecionar_marca_quadro(self.marca_sugerida_quadro())
            self.gerar_textos()
            self.carregar_campos_eletrodos(carregar_qcb=True)
            self.atualizar_status_sensores()
            self.atualizar_destaque_cards()

    # ---------------------------------------------------------------- cabos dos eletrodos
    def carregar_campos_eletrodos(self, carregar_qcb=True):
        """Se houver valores gravados no QCB, preenche PNE/PND e atualiza a prévia."""
        self.carregando_eletrodos = True
        try:
            quadro = self.quadro_atual()
            if carregar_qcb and quadro is not None:
                p_ne = quadro.LookupParameter(PARAM_PROF_NE)
                p_nd = quadro.LookupParameter(PARAM_PROF_ND)
                if p_ne is not None and p_ne.HasValue and p_ne.AsDouble() > 0:
                    val_ne = interno_para_metros(p_ne.AsDouble())
                    self.TxtEletrodoPNE.Text = u'{:.6f}'.format(val_ne).rstrip(u'0').rstrip(u'.').replace(u'.', u',')
                if p_nd is not None and p_nd.HasValue and p_nd.AsDouble() > 0:
                    val_nd = interno_para_metros(p_nd.AsDouble())
                    self.TxtEletrodoPND.Text = u'{:.6f}'.format(val_nd).rstrip(u'0').rstrip(u'.').replace(u'.', u',')
        finally:
            self.carregando_eletrodos = False
        self.atualizar_previa_eletrodos()

    def eletrodo_dado_mudou(self, sender, e):
        if not getattr(self, 'carregando_eletrodos', False):
            self.atualizar_previa_eletrodos()

    def _mostrar_aviso_eletrodo(self, texto, eh_erro=False):
        if not texto:
            self.BrdEletrodoAviso.Visibility = Visibility.Collapsed
            self.TxtEletrodoAviso.Text = u''
            return
        self.BrdEletrodoAviso.Visibility = Visibility.Visible
        self.TxtEletrodoAviso.Text = texto
        if eh_erro:
            self.BrdEletrodoAviso.Background = brush('#F8D7DA')
            self.BrdEletrodoAviso.BorderBrush = brush('#A93232')
            self.TxtEletrodoAviso.Foreground = brush('#7A1C1C')
        else:
            self.BrdEletrodoAviso.Background = BG_SEM_VALOR
            self.BrdEletrodoAviso.BorderBrush = BORDA_SEM_VALOR
            self.TxtEletrodoAviso.Foreground = brush('#7A4B00')

    def _limpar_previa_comprimentos(self):
        self.TxtEletrodoPREF.Text = u'Profundidade de Referência (Nível Dinâmico + 10 m): —'
        self.TxtEletrodoLNE.Text = u'Cabo Nível Estático (+5%): —'
        self.TxtEletrodoLND.Text = u'Cabo Nível Dinâmico (+5%): —'
        self.TxtEletrodoLREF.Text = u'Cabo Referência (+5%): —'
        self.TxtEletrodoTotal.Text = u'Total (3 cabos): —'

    def _avaliar_eletrodos(self, exigir_campos=False):
        """Executa localização XY, validações e cálculo.
        Retorna (resultado_dict, dh_m, metodo_loc, por_aproximacao, erro_msg).
        """
        quadro = self.quadro_atual()
        bomba = getattr(self, 'element', None)
        dh_m, metodo_loc, por_aprox, erro_loc = calcular_distancia_horizontal_qcb_poco(bomba, quadro)
        if erro_loc:
            return None, None, None, False, erro_loc

        pbomba_m = ler_profundidade_bomba_metros(bomba)

        t_pne = to_text(self.TxtEletrodoPNE.Text).strip()
        t_pnd = to_text(self.TxtEletrodoPND.Text).strip()
        if not exigir_campos and not t_pne and not t_pnd:
            return None, dh_m, metodo_loc, por_aprox, None

        res, erro_calc = calcular_cabos_eletrodos(t_pne, t_pnd, dh_m, pbomba_m)
        return res, dh_m, metodo_loc, por_aprox, erro_calc

    def atualizar_previa_eletrodos(self):
        quadro = self.quadro_atual()
        res, dh_m, metodo_loc, por_aprox, erro = self._avaliar_eletrodos(exigir_campos=False)
        _, eh_distante = self.info_distancia_quadro()

        if dh_m is not None:
            self.TxtEletrodoDH.Text = u'Distância horizontal (Quadro–Poço): {:.2f} m'.format(dh_m).replace(u'.', u',')
            obs_aprox = u' (por aproximação)' if por_aprox else u''
            self.TxtEletrodoMetodo.Text = u'Localização: {}{}'.format(metodo_loc, obs_aprox)
        else:
            self.TxtEletrodoDH.Text = u'Distância horizontal (Quadro–Poço): —'
            self.TxtEletrodoMetodo.Text = u'Localização: indisponível'

        tot_gravado = 0.0
        self.TxtEletrodoStatus.Foreground = COR_DICA
        self.TxtEletrodoStatus.FontWeight = FontWeights.Normal
        if quadro is not None:
            p_tot = quadro.LookupParameter(PARAM_CABO_TOTAL)
            if p_tot is not None and p_tot.HasValue and p_tot.AsDouble() > 0:
                tot_gravado = interno_para_metros(p_tot.AsDouble())
                if res is not None and abs(res['l_total'] - tot_gravado) > 0.015:
                    self.TxtEletrodoStatus.Text = u'Gravado: {:.2f} m → Alterado: {:.2f} m (não gravado)'.format(
                        tot_gravado, res['l_total']).replace(u'.', u',')
                    self.TxtEletrodoStatus.Foreground = brush('#9A5B00')
                    self.TxtEletrodoStatus.FontWeight = FontWeights.SemiBold
                else:
                    self.TxtEletrodoStatus.Text = u'Gravado no quadro: {:.2f} m (total).'.format(tot_gravado).replace(u'.', u',')
            elif p_tot is None:
                self.TxtEletrodoStatus.Text = u'Parâmetros serão criados no quadro ao gravar.'
            else:
                if res is not None:
                    self.TxtEletrodoStatus.Text = u'Pronto para gravar no quadro ({:.2f} m).'.format(res['l_total']).replace(u'.', u',')
                    self.TxtEletrodoStatus.Foreground = brush('#1F5FA8')
                    self.TxtEletrodoStatus.FontWeight = FontWeights.SemiBold
                else:
                    self.TxtEletrodoStatus.Text = u'Quadro ainda sem cabos de eletrodos gravados.'
        else:
            self.TxtEletrodoStatus.Text = u'Nenhum quadro compatível selecionado.'

        self.BtnZerarEletrodos.Visibility = (
            Visibility.Visible if (quadro is not None and tot_gravado > 0) else Visibility.Collapsed
        )
        self.atualizar_rotulo_gravar_todos()

        avisos_info = []
        if eh_distante:
            avisos_info.append(
                u'Bomba distante (> 200 m → Relé de Subcarga): verifique se este poço utilizará eletrodos de nível.')
        if por_aprox:
            avisos_info.append(
                u'Cálculo por aproximação pelos pontos de inserção das famílias (conector elétrico ausente).')
        texto_info = u'\n'.join(avisos_info)

        if erro:
            self._limpar_previa_comprimentos()
            self._mostrar_aviso_eletrodo(erro, eh_erro=True)
            return

        if res is None:
            self._limpar_previa_comprimentos()
            self._mostrar_aviso_eletrodo(texto_info or None, eh_erro=False)
            return

        self.TxtEletrodoPREF.Text = u'Profundidade de Referência (Nível Dinâmico + 10 m): {:.2f} m'.format(res['pref']).replace(u'.', u',')
        self.TxtEletrodoLNE.Text = u'Cabo Nível Estático (+5%): {:.2f} m'.format(res['l_ne']).replace(u'.', u',')
        self.TxtEletrodoLND.Text = u'Cabo Nível Dinâmico (+5%): {:.2f} m'.format(res['l_nd']).replace(u'.', u',')
        self.TxtEletrodoLREF.Text = u'Cabo Referência (+5%): {:.2f} m'.format(res['l_ref']).replace(u'.', u',')
        self.TxtEletrodoTotal.Text = u'Total (3 cabos): {:.2f} m'.format(res['l_total']).replace(u'.', u',')

        self._mostrar_aviso_eletrodo(texto_info or None, eh_erro=False)

    def gravar_eletrodos(self, sender, e):
        res, dh_m, metodo_loc, por_aprox, erro = self._avaliar_eletrodos(exigir_campos=True)
        if erro:
            forms.alert(erro, title=u'Aviso')
            return

        quadro = self.quadro_atual()
        bomba = getattr(self, 'element', None)
        fmt_num = lambda v: u'{:.2f}'.format(v).replace(u'.', u',')
        obs_aprox = u' (por aproximação)' if por_aprox else u''
        resumo = (
            u'Gravar cabos dos 3 eletrodos no quadro?\n\n'
            u'Quadro: {qcb}\n'
            u'Bomba: {bomba}\n'
            u'Distância horizontal (Quadro–Poço): {dh} m [{metodo}{obs}]\n'
            u'Nível Estático: {pne} m | Nível Dinâmico: {pnd} m | Referência: {pref} m\n\n'
            u'Cabo Nível Estático (+5%): {lne} m\n'
            u'Cabo Nível Dinâmico (+5%): {lnd} m\n'
            u'Cabo Referência (+5%): {lref} m\n'
            u'Total (3 cabos): {ltot} m\n'
            u'Especificação: {sec} | {tipo}'
        ).format(
            qcb=to_text(self.CmbQuadros.SelectedItem),
            bomba=identificacao_bomba_para_qcb(bomba),
            dh=fmt_num(dh_m),
            metodo=metodo_loc,
            obs=obs_aprox,
            pne=fmt_num(res['pne']),
            pnd=fmt_num(res['pnd']),
            pref=fmt_num(res['pref']),
            lne=fmt_num(res['l_ne']),
            lnd=fmt_num(res['l_nd']),
            lref=fmt_num(res['l_ref']),
            ltot=fmt_num(res['l_total']),
            sec=res['secao'],
            tipo=res['tipo'],
        )

        if not forms.alert(resumo, title=u'Confirmar', yes=True, no=True):
            return

        linhas = []
        problemas = []
        try:
            criados, avisos = gravar_eletrodos_qcb(quadro, bomba, res, dh_m, metodo_loc)
            linhas.append(u'Cabos dos eletrodos gravados no QCB (Total: {:.2f} m).'.format(res['l_total']).replace(u'.', u','))
            if criados:
                linhas.append(u'Parâmetros compartilhados criados/vinculados ({}): {}.'.format(
                    len(criados), u', '.join(criados)))
            if por_aprox:
                linhas.append(u'Método de localização registrado: {} (por aproximação).'.format(metodo_loc))
            else:
                linhas.append(u'Método de localização registrado: {}.'.format(metodo_loc))
            for a in avisos:
                problemas.append((quadro, u'Aviso do Revit: ' + a))
        except Exception as ex:
            linhas.append(u'Cabos dos eletrodos: NÃO foram gravados. Veja o motivo na tabela.')
            problemas.append((quadro, erro_amigavel(ex)))

        self.atualizar_previa_eletrodos()
        self.mostrar_resultado(linhas, problemas)

    def zerar_eletrodos(self, sender, e):
        quadro = self.quadro_atual()
        if quadro is None:
            return
        if not forms.alert(
                u'Zerar os parâmetros de cabos dos eletrodos gravados no quadro "{}"?'.format(
                    to_text(self.CmbQuadros.SelectedItem)),
                title=u'Confirmar', yes=True, no=True):
            return
        linhas = []
        problemas = []
        try:
            avisos = zerar_eletrodos_qcb(quadro)
            self.carregando_eletrodos = True
            try:
                self.TxtEletrodoPNE.Text = u''
                self.TxtEletrodoPND.Text = u''
            finally:
                self.carregando_eletrodos = False
            linhas.append(u'Cabos dos eletrodos zerados no QCB.')
            for a in avisos:
                problemas.append((quadro, u'Aviso do Revit: ' + a))
        except Exception as ex:
            linhas.append(u'Não foi possível zerar os cabos dos eletrodos.')
            problemas.append((quadro, erro_amigavel(ex)))

        self.atualizar_previa_eletrodos()
        self.mostrar_resultado(linhas, problemas)

    def criar_tabela_eletrodos(self, sender, e):
        linhas = []
        problemas = []
        schedule = None
        try:
            schedule, criada_agora, criados, avisos, modelo_aplicado = criar_ou_atualizar_tabela_eletrodos()
            acao = u'criada' if criada_agora else u'atualizada'
            linhas.append(u'Tabela "{}" {} com sucesso.'.format(schedule.Name, acao))
            if modelo_aplicado:
                linhas.append(u'Modelo de vista "{}" aplicado.'.format(MODELO_VISTA_TABELA_ELETRODOS))
            else:
                linhas.append(u'Modelo de vista "{}" não encontrado no projeto (mantido sem modelo).'.format(MODELO_VISTA_TABELA_ELETRODOS))
            if criados:
                linhas.append(u'Parâmetros compartilhados criados/vinculados ({}): {}.'.format(
                    len(criados), u', '.join(criados)))
            for a in avisos:
                problemas.append((schedule, u'Aviso do Revit: ' + a))
        except Exception as ex:
            linhas.append(u'Não foi possível criar/atualizar a tabela dos eletrodos.')
            problemas.append((None, erro_amigavel(ex)))

        self.atualizar_previa_eletrodos()
        self.mostrar_resultado(linhas, problemas, tabela=schedule)

    def gerar_perfil_poco_click(self, sender, e):
        incluir_el = bool(
            getattr(self, 'ChkPerfilIncluirEletrodos', None) is not None
            and self.ChkPerfilIncluirEletrodos.IsChecked == True
        )
        pne = valor_numero(to_text(self.TxtEletrodoPNE.Text).strip())
        pnd = valor_numero(to_text(self.TxtEletrodoPND.Text).strip())
        pbomba = valor_numero(self.valor_campo('Profundidade'))

        if incluir_el:
            if pne is None or pnd is None or pne <= 0 or pnd <= pne:
                forms.alert(
                    u'Para gerar o perfil com eletrodos, informe Nível Estático (NE) e Nível Dinâmico (ND) válidos (0 < NE < ND).',
                    title=u'Níveis do poço',
                )
                return
            if pbomba is not None and pbomba > 0 and (pnd + 10.0) > (pbomba + 1e-6):
                forms.alert(
                    u'O eletrodo REF ({:.1f} m) ficaria abaixo da bomba ({:.1f} m). Revise NE, ND ou Profundidade.'.format(
                        pnd + 10.0, pbomba).replace(u'.', u','),
                    title=u'Aviso de profundidade',
                )
                return

        vazao = valor_numero(self.valor_campo('Vazao'))
        mca = valor_numero(self.valor_campo('MCA'))
        pot_cv = to_text(self.valor_campo('Potencia')).strip()
        marca_txt = to_text(self.TxtBombaMarca.Text).replace(u'REF.:', u'').strip()
        nome_b = nome_elemento(self.element) if self.element is not None else u'Poço'

        linhas = []
        problemas = []
        vista = None
        try:
            vista, criada_agora, avisos = gerar_ou_atualizar_vista_perfil_poco(
                nome_b,
                pne,
                pnd,
                pbomba,
                incluir_eletrodos=incluir_el,
                modelo_bomba=marca_txt,
                pot_cv=pot_cv,
                vazao_m3h=vazao,
                amt_mca=mca,
            )
            acao = u'criada' if criada_agora else u'atualizada'
            linhas.append(u'Vista de Desenho "{}" {} em escala 1:1.'.format(vista.Name, acao))
            linhas.append(
                u'Eletrodos de nível (NE, ND, REF): {}.'.format(
                    u'incluídos no perfil' if (incluir_el and pne and pnd) else u'omitidos (sem sensores)')
            )
            for a in avisos:
                problemas.append((vista, u'Aviso do Revit: ' + a))
        except Exception as ex:
            linhas.append(u'Não foi possível gerar o Perfil Esquemático do Poço.')
            problemas.append((None, erro_amigavel(ex)))

        self.mostrar_resultado(linhas, problemas, tabela=vista)

    # ==========================================================================
    # 6. JANELA: GRAVAÇÃO E PAINEL DE RESULTADO
    # ==========================================================================
    def tecla_atalho(self, sender, e):
        """Esc: fecha o resultado ou cancela. Ctrl+Enter: Gravar Todos."""
        if e.Key == Key.Escape:
            e.Handled = True
            if self.PnlResultado.Visibility == Visibility.Visible:
                self.fechar_resultado()
            else:
                self.Close()
        elif (e.Key == Key.Enter and (Keyboard.Modifiers & ModifierKeys.Control) == ModifierKeys.Control
              and self.PnlResultado.Visibility != Visibility.Visible):
            e.Handled = True
            self.fazer_selecionados(sender, e)

    def fazer_selecionados(self, sender, e):
        funcoes = ['dados', 'bomba']
        if self.quadros:   # sem quadro compativel no projeto, grava so dados e bomba
            funcoes.append('quadro')
            if (to_text(self.TxtEletrodoPNE.Text).strip()
                    and to_text(self.TxtEletrodoPND.Text).strip()):
                funcoes.append('eletrodos')
        if getattr(self, 'inversores', None) and self._eh_quadro_inversor_selecionado():
            if to_text(self.TxtInversorNovo.Text).strip():
                funcoes.append('inversor')
        self.executar(funcoes)

    def dados_funcao(self, funcao):
        """(elemento, texto, preferir_tipo, nome para mostrar)"""
        if funcao == 'bomba':
            return self.element, to_text(self.TxtBombaNovo.Text).strip(), True, u'Bomba'
        if funcao == 'inversor':
            return self.inversor_atual(), to_text(self.TxtInversorNovo.Text).strip(), True, u'Inversor'
        quadro = self.quadro_atual()
        return quadro, to_text(self.TxtQuadroNovo.Text).strip(), False, u'Quadro'

    def validar_dados(self):
        for p, rotulo, _, depois in self.alteracoes():
            if not depois or depois == SEM_VALOR:
                return u'Preencha {} antes de gravar os dados.'.format(rotulo)
            numerico = p.StorageType != DB.StorageType.String
            if numerico and valor_numero(depois) is None:
                return u'{}: digite só o número, como 2,5.'.format(rotulo)
        return None

    def validar(self, funcoes):
        for funcao in funcoes:
            if funcao == 'dados':
                erro = self.validar_dados()
                if erro:
                    return erro
                if funcoes == ['dados'] and not self.alteracoes():
                    return u'Nenhum dado foi alterado.'
                continue
            if funcao == 'eletrodos':
                _, _, _, _, erro_el = self._avaliar_eletrodos(exigir_campos=True)
                if erro_el:
                    return erro_el
                continue
            el, texto, _, nome = self.dados_funcao(funcao)
            if el is None:
                return u'Escolha um quadro na lista de quadros.'
            if not texto:
                return u'A descrição de {} está vazia.'.format(nome.lower())
            if SEM_VALOR in texto:
                return (u'A descrição de {} tem um valor que não pôde ser lido (—). '
                        u'Preencha o dado ou ajuste o texto antes de gravar.').format(nome.lower())
        return None

    def zoom_elemento(self, el, nome):
        if el is None:
            forms.alert(u'Nenhum(a) {} selecionado(a).'.format(nome), title=u'Aviso')
            return
        try:
            uidoc.ShowElements(el.Id)
        except Exception as ex:
            forms.alert(u'Não foi possível centralizar na vista ativa:\n{}'.format(ex), title=u'Aviso')

    def atualizar_lista_bombas(self, selecionar_indice=None):
        """Atualiza os rótulos do seletor de bombas com checklist de status."""
        if not hasattr(self, 'rotulos_base'):
            self.rotulos_base = list(self.rotulos)
        if selecionar_indice is None:
            selecionar_indice = self.CmbBomba.SelectedIndex
        novos = []
        for idx, bomba in enumerate(self.bombas):
            base = self.rotulos_base[idx]
            p_desc, _ = localizar_descricao(bomba, True)
            tem_desc = bool(p_desc is not None and to_text(p_desc.AsString()).strip())
            qtd_sens = 3 - len(sensores_faltantes(bomba))
            tag_b = u'✓' if tem_desc else u'…'
            novos.append(u'{}  [Bomba {} | Sens {}/3]'.format(base, tag_b, qtd_sens))
        trocando_ant = getattr(self, 'trocando', False)
        self.trocando = True
        try:
            self.rotulos = novos
            self.CmbBomba.ItemsSource = novos
            if 0 <= selecionar_indice < len(novos):
                self.CmbBomba.SelectedIndex = selecionar_indice
        finally:
            self.trocando = trocando_ant

    def atualizar_status_sensores(self):
        """Atualiza o texto de status, o rótulo do botão de lançar e a visibilidade de remover."""
        if not hasattr(self, 'TxtSensoresStatus'):
            return
        if self.element is None:
            self.TxtSensoresStatus.Text = u''
            self.BtnLancarSensores.Content = u'Lançar sensores'
            self.BtnLancarSensores.IsEnabled = False
            self.BtnRemoverSensores.Visibility = Visibility.Collapsed
            return
        faltantes = sensores_faltantes(self.element)
        presentes = 3 - len(faltantes)
        if presentes == 3:
            self.TxtSensoresStatus.Text = u'Sensores de nível: 3/3 presentes no projeto'
            self.TxtSensoresStatus.Foreground = brush('#1E5F4A')
            self.BtnLancarSensores.Content = u'Sensores (3/3) ✓'
            self.BtnLancarSensores.IsEnabled = False
            self.BtnRemoverSensores.Visibility = Visibility.Visible
        elif presentes > 0:
            self.TxtSensoresStatus.Text = u'Sensores de nível: {}/3 presentes (faltam: {})'.format(
                presentes, u', '.join(faltantes))
            self.TxtSensoresStatus.Foreground = brush('#9A5B00')
            self.BtnLancarSensores.Content = u'Lançar sensores ({}/3)'.format(presentes)
            self.BtnLancarSensores.IsEnabled = True
            self.BtnRemoverSensores.Visibility = Visibility.Visible
        else:
            self.TxtSensoresStatus.Text = u'Sensores de nível: 0/3 presentes'
            self.TxtSensoresStatus.Foreground = COR_DICA
            self.BtnLancarSensores.Content = u'Lançar sensores (0/3)'
            self.BtnLancarSensores.IsEnabled = True
            self.BtnRemoverSensores.Visibility = Visibility.Collapsed
        if hasattr(self, 'ChkPerfilIncluirEletrodos'):
            self.ChkPerfilIncluirEletrodos.IsChecked = (presentes > 0)

    def atualizar_aviso_circuito(self):
        """Compara Fase/Tensão do formulário com o circuito elétrico conectado à bomba no Revit."""
        if not hasattr(self, 'BrdCircuitoAviso'):
            return
        tensao_circ, polos_circ = info_circuito_bomba(self.element)
        if tensao_circ is None and polos_circ is None:
            self.BrdCircuitoAviso.Visibility = Visibility.Collapsed
            return
        divergencias = []
        raw_fase = self.valor_campo('Fase')
        fase_form = self.nome_fase(raw_fase).lower()
        if polos_circ is not None and fase_form:
            if polos_circ == 3 and u'tri' not in fase_form:
                divergencias.append(u'circuito é 3 polos (trifásico), mas Fase está "{}"'.format(self.nome_fase(raw_fase)))
            elif polos_circ in (1, 2) and u'tri' in fase_form:
                divergencias.append(u'circuito é {} polo(s), mas Fase está "{}"'.format(polos_circ, self.nome_fase(raw_fase)))
        v_form = valor_numero(self.valor_campo('Tensao'))
        if tensao_circ is not None and v_form is not None and abs(tensao_circ - v_form) > 15.0:
            divergencias.append(u'circuito está em {:.0f} V, mas Tensão está {:.0f} V'.format(tensao_circ, v_form))
        if divergencias:
            self.TxtCircuitoAviso.Text = u'Atenção (circuito Revit): {}.'.format(u'; '.join(divergencias))
            self.BrdCircuitoAviso.Visibility = Visibility.Visible
        else:
            self.BrdCircuitoAviso.Visibility = Visibility.Collapsed

    def atualizar_destaque_cards(self):
        """Destaca borda dos cards com alterações não gravadas."""
        cor_padrao = brush('#C9D2DE')
        cor_pendente = brush('#D9822B')
        if hasattr(self, 'GrpDados'):
            self.GrpDados.BorderBrush = cor_pendente if self.alteracoes() else cor_padrao
        if hasattr(self, 'GrpBomba'):
            b_atual = to_text(self.TxtBombaAtual.Text).strip()
            b_novo = to_text(self.TxtBombaNovo.Text).strip()
            alterado_b = bool(b_novo) and b_novo != b_atual and b_atual != u'(vazio)'
            self.GrpBomba.BorderBrush = cor_pendente if (alterado_b or b_atual == u'(vazio)') and bool(b_novo) else cor_padrao
        if hasattr(self, 'GrpQuadro'):
            q_atual = to_text(self.TxtQuadroAtual.Text).strip()
            q_novo = to_text(self.TxtQuadroNovo.Text).strip()
            self.GrpQuadro.BorderBrush = cor_pendente if bool(q_novo) and q_novo != q_atual else cor_padrao

    def remover_sensores_click(self, sender, e):
        if self.element is None:
            return
        ids = sensores_existentes_bomba(self.element)
        if not ids:
            self.atualizar_status_sensores()
            return
        if not forms.alert(
                u'Remover {} sensor(es) de nível ({}) lançados para esta bomba?'
                .format(len(ids), NOME_FAMILIA_SENSOR),
                title=u'Confirmar', yes=True, no=True):
            return
        linhas = []
        problemas = []
        try:
            qtd, avisos_r = remover_sensores_nivel(self.element)
            linhas.append(u'Sensores de nível: {} instância(s) removida(s).'.format(qtd))
            for a in avisos_r:
                problemas.append((self.element, u'Aviso do Revit: ' + a))
        except Exception as ex:
            linhas.append(u'Sensores de nível: NÃO foi possível remover.')
            problemas.append((self.element, erro_amigavel(ex)))
        self.atualizar_status_sensores()
        self.atualizar_lista_bombas()
        self.mostrar_resultado(linhas, problemas)

    def lancar_sensores_click(self, sender, e):
        if self.element is None:
            forms.alert(u'Nenhuma bomba selecionada.', title=u'Aviso')
            return
        faltantes = sensores_faltantes(self.element)
        if not faltantes:
            forms.alert(
                u'Os 3 sensores de nível ({}) já estão presentes no projeto para esta bomba.'
                .format(NOME_FAMILIA_SENSOR),
                title=u'Aviso')
            return
        if not forms.alert(
                u'Lançar {} sensor(es) de nível ({}: {}) ao lado do poço?'
                .format(len(faltantes), NOME_FAMILIA_SENSOR, u', '.join(faltantes)),
                title=u'Confirmar', yes=True, no=True):
            return
        linhas = []
        problemas = []
        try:
            qtd_s, avisos_s = garantir_sensores_nivel(self.element)
            linhas.append(
                u'Sensores de nível ({}): {} instância(s) lançada(s) ao lado do poço.'
                .format(NOME_FAMILIA_SENSOR, qtd_s))
            for aviso_s in avisos_s:
                problemas.append((self.element, u'Aviso do Revit: ' + aviso_s))
        except Exception as ex_s:
            linhas.append(u'Sensores de nível: NÃO foram lançados. Veja o motivo na tabela.')
            problemas.append((self.element, erro_amigavel(ex_s)))
        self.atualizar_status_sensores()
        self.atualizar_lista_bombas()
        self.mostrar_resultado(linhas, problemas)

    def executar(self, funcoes):
        erro = self.validar(funcoes)
        if erro:
            forms.alert(erro, title=u'Aviso')
            return
        mudancas = self.alteracoes() if 'dados' in funcoes else []
        partes = []
        if mudancas:
            nomes = [u'{}: {} → {}'.format(m[1], m[2], m[3]) for m in mudancas]
            partes.append(u'Dados da Bomba:\n{}'.format(u'\n'.join(nomes)))
        for funcao in funcoes:
            if funcao == 'dados':
                continue
            if funcao == 'eletrodos':
                res_el, dh_el, met_el, _, _ = self._avaliar_eletrodos(exigir_campos=True)
                fmt_num = lambda v: u'{:.2f}'.format(v).replace(u'.', u',')
                partes.append(
                    u'Cabos dos Eletrodos (QCB):\n'
                    u'NE: {} m | ND: {} m | REF: {} m | Total: {} m (Dist. horiz.: {} m [{}])'.format(
                        fmt_num(res_el['l_ne']), fmt_num(res_el['l_nd']),
                        fmt_num(res_el['l_ref']), fmt_num(res_el['l_total']),
                        fmt_num(dh_el), met_el))
                continue
            el, texto, preferir_tipo, nome = self.dados_funcao(funcao)
            p, _ = localizar_descricao(el, preferir_tipo)
            criar = u'\n(o parâmetro será criado como tipo)' if p is None else u''
            partes.append(u'{}:\n{}{}'.format(nome, texto, criar))
            if funcao == 'quadro':
                _, eh_dist = self.info_distancia_quadro()
                if not eh_dist:
                    faltam = sensores_faltantes(self.element)
                    if faltam:
                        partes.append(
                            u'Sensores de Nível ({}): {} instância(s) ({}) serão lançadas ao lado do poço.'
                            .format(NOME_FAMILIA_SENSOR, len(faltam), u', '.join(faltam)))
                    else:
                        partes.append(
                            u'Sensores de Nível ({}): já presentes no projeto (3/3).'
                            .format(NOME_FAMILIA_SENSOR))
        if not partes:
            forms.alert(u'Nenhum dado foi alterado.', title=u'Aviso')
            return
        if not forms.alert(u'Gravar?\n\n{}'.format(u'\n\n'.join(partes)),
                           title=u'Confirmar', yes=True, no=True):
            return

        linhas = []
        problemas = []
        gravou = False
        dados_ok = False
        tg = DB.TransactionGroup(doc, NOME_FERRAMENTA)
        tg.Start()
        try:
            for funcao in funcoes:
                if funcao == 'dados':
                    if not mudancas:
                        linhas.append(u'Dados: nenhum valor alterado.')
                        continue
                    try:
                        avisos = gravar_dados([(m[0], m[1], m[3]) for m in mudancas])
                        gravou = dados_ok = True
                        linhas.append(u'Dados: {} valor(es) gravado(s).'.format(len(mudancas)))
                        problemas += [(self.element, u'Aviso do Revit: ' + a) for a in avisos]
                    except Exception as ex:
                        linhas.append(u'Dados: NÃO foram gravados. Veja o motivo na tabela.')
                        problemas.append((self.element, erro_amigavel(ex)))
                        # As descrições dependem dos dados: sem eles, nada mais é gravado
                        nomes_falha = {'bomba': u'Bomba', 'quadro': u'Quadro', 'eletrodos': u'Cabos dos eletrodos'}
                        for resto in funcoes[funcoes.index('dados') + 1:]:
                            nome = nomes_falha.get(resto, resto)
                            linhas.append(u'{}: não gravado, porque os Dados falharam.'.format(nome))
                        break
                    continue
                if funcao == 'eletrodos':
                    quadro = self.quadro_atual()
                    try:
                        res_el, dh_el, met_el, _, erro_el = self._avaliar_eletrodos(exigir_campos=True)
                        if erro_el:
                            raise Exception(erro_el)
                        criados_el, avisos_el = gravar_eletrodos_qcb(quadro, self.element, res_el, dh_el, met_el)
                        gravou = True
                        linhas.append(u'Cabos dos eletrodos: gravados no QCB ({:.2f} m total).'.format(
                            res_el['l_total']).replace(u'.', u','))
                        if criados_el:
                            linhas.append(u'Parâmetros compartilhados criados/vinculados ({}): {}.'.format(
                                len(criados_el), u', '.join(criados_el)))
                        for aviso in avisos_el:
                            problemas.append((quadro, u'Aviso do Revit: ' + aviso))
                    except Exception as ex:
                        linhas.append(u'Cabos dos eletrodos: NÃO foram gravados. Veja o motivo na tabela.')
                        problemas.append((quadro, erro_amigavel(ex)))
                    continue
                el, texto, preferir_tipo, nome = self.dados_funcao(funcao)
                if funcao == 'bomba':
                    rotulo = nome
                    texto_marca = to_text(self.TxtBombaMarca.Text).strip()
                elif funcao == 'inversor':
                    rotulo = u'Inversor {}'.format(to_text(self.CmbInversores.SelectedItem))
                    texto_marca = to_text(self.TxtInversorModelo.Text).strip()
                else:
                    rotulo = u'Quadro {}'.format(to_text(self.CmbQuadros.SelectedItem))
                    texto_marca = self.valor_marca_quadro()
                try:
                    avisos = gravar_descricao(el, texto, preferir_tipo, nome, texto_marca, usar_modelo=True)
                    gravou = True
                    msg_grav = u'{}: descrição gravada.'.format(rotulo)
                    if texto_marca:
                        msg_grav = u'{}: descrição e modelo gravados.'.format(rotulo)
                    linhas.append(msg_grav)
                    for aviso in avisos:
                        problemas.append((el, u'Aviso do Revit: ' + aviso))
                    if funcao == 'quadro':
                        _, eh_dist = self.info_distancia_quadro()
                        if not eh_dist:
                            try:
                                qtd_s, avisos_s = garantir_sensores_nivel(self.element)
                                if qtd_s > 0:
                                    linhas.append(
                                        u'Sensores de nível ({}): {} instância(s) lançada(s) ao lado do poço.'
                                        .format(NOME_FAMILIA_SENSOR, qtd_s))
                                else:
                                    linhas.append(
                                        u'Sensores de nível ({}): já presentes no projeto (3/3).'
                                        .format(NOME_FAMILIA_SENSOR))
                                for aviso_s in avisos_s:
                                    problemas.append((self.element, u'Aviso do Revit: ' + aviso_s))
                            except Exception as ex_s:
                                linhas.append(u'Sensores de nível: NÃO foram lançados. Veja o motivo na tabela.')
                                problemas.append((self.element, erro_amigavel(ex_s)))
                except Exception as ex:
                    linhas.append(u'{}: NÃO foi gravado. Veja o motivo na tabela.'.format(rotulo))
                    problemas.append((el, erro_amigavel(ex)))
            if gravou:
                tg.Assimilate()       # vira um único passo no Ctrl+Z do Revit
            else:
                tg.RollBack()
        except Exception as ex:
            if tg.HasStarted() and not tg.HasEnded():
                tg.RollBack()
            dados_ok = False
            linhas = [u'Nada foi gravado.']
            problemas.append((None, u'Erro geral: {}'.format(ex)))

        if dados_ok:
            self.ler_dados()
        self.atualizar_bomba()
        self.atualizar_quadro()
        self.atualizar_inversor()
        self.atualizar_status_sensores()
        self.atualizar_lista_bombas()
        self.atualizar_destaque_cards()
        self.mostrar_resultado(linhas, problemas)

    def mostrar_resultado(self, linhas, problemas=None, tabela=None):
        """Painel por cima da janela. problemas: [(elemento ou None, u'motivo'), ...]"""
        problemas = problemas or []
        self.tabela_criada = tabela
        if problemas:
            self.BrdResultadoTopo.Background = brush('#A93232')
            self.TxtResultadoTitulo.Text = u'Processo concluído com problemas'
        else:
            self.BrdResultadoTopo.Background = brush('#1E7B4A')
            self.TxtResultadoTitulo.Text = u'Processo concluído com sucesso'
        self.TxtResultadoMensagem.Text = u'\n'.join(linhas)
        self.problemas = [LinhaProblema(el, msg) for el, msg in problemas]
        vis = Visibility.Visible if self.problemas else Visibility.Collapsed
        self.PnlResultadoProblemas.Visibility = vis
        self.BtnResultadoTxt.Visibility = vis
        self.BtnResultadoTxt.Content = u'Salvar tabela em TXT…'
        self.BtnResultadoSelecionar.Content = u'Selecionar no Revit'
        self.BtnResultadoSelecionar.Visibility = (
            Visibility.Visible if any(p.eid is not None for p in self.problemas) else Visibility.Collapsed)
        self.BtnResultadoAbrirTabela.Content = (
            u'Abrir perfil' if isinstance(tabela, DB.ViewDrafting) else u'Abrir tabela'
        )
        self.BtnResultadoAbrirTabela.Visibility = (
            Visibility.Visible if tabela is not None else Visibility.Collapsed)
        self.TxtResultadoProblemas.Text = u'Não foi possível ({}):'.format(len(self.problemas))
        self.LvProblemas.ItemsSource = self.problemas
        self.PnlResultado.Visibility = Visibility.Visible
        self.BtnResultadoOk.Focus()

    def fechar_resultado(self):
        self.PnlResultado.Visibility = Visibility.Collapsed

    def abrir_tabela_resultado(self, sender, e):
        if self.tabela_criada is not None:
            self.abrir_tabela_ao_fechar = self.tabela_criada
        self.PnlResultado.Visibility = Visibility.Collapsed
        self.Close()

    def selecionar_problemas(self, sender, e):
        linhas = list(self.LvProblemas.SelectedItems) or self.problemas
        ids = List[DB.ElementId]()
        for p in linhas:
            el = p.elemento()
            if el is not None:
                ids.Add(el.Id)
        uidoc.Selection.SetElementIds(ids)
        if ids.Count:
            self.BtnResultadoSelecionar.Content = u'{} selecionado(s) ✓'.format(ids.Count)
        else:
            self.BtnResultadoSelecionar.Content = u'Nada para selecionar no modelo'

    def salvar_problemas_txt(self, sender, e):
        nome = sanitize_filename(u'{} - problemas {}'.format(
            NOME_FERRAMENTA, datetime.datetime.now().strftime('%Y-%m-%d %H%M')))
        caminho = forms.save_file(file_ext='txt', default_name=nome, title=u'Salvar tabela de problemas')
        if not caminho:
            return
        limpar = lambda t: to_text(t).replace(u'\t', u' ').replace(u'\n', u' ')
        linhas = [NOME_FERRAMENTA, u'Projeto: ' + to_text(doc.Title),
                  u'Gerado em ' + datetime.datetime.now().strftime('%d/%m/%Y %H:%M'), u'',
                  u'Id\tElemento\tProblema']
        linhas += [u'{}\t{}\t{}'.format(p.Id, limpar(p.Elemento), limpar(p.Problema)) for p in self.problemas]
        try:
            with io.open(caminho, 'w', encoding='utf-8-sig', newline=u'\r\n') as f:
                f.write(u'\n'.join(linhas) + u'\n')
            self.BtnResultadoTxt.Content = u'TXT salvo ✓'
            self.BtnResultadoTxt.ToolTip = caminho
        except Exception as ex:
            forms.alert(u'Não foi possível salvar o TXT:\n{}\n\n{}'.format(caminho, ex), title=u'Erro')

    def ao_fechar(self, sender, e):
        if getattr(self, 'pedir_eletrodutos', False) or getattr(self, 'pedir_lancar_quadro', False):
            return
        if self.alteracoes() and not forms.alert(
                u'Os dados editados ainda não foram gravados. Fechar mesmo assim?',
                title=u'Dados não gravados', yes=True, no=True):
            e.Cancel = True


# ==========================================================================
# 7. MAIN
# ==========================================================================
def _selecionar_e_lancar_cabo_eletrodutos(cabo, usar_rede):
    """Executa PickObjects e gravação fora de qualquer janela WPF modal."""
    if cabo is None:
        return None

    refs = None
    try:
        prompt = u'Selecione o(s) eletroduto(s) para lançar {} e clique em Concluir (ESC cancela)'.format(
            cabo['descricao'])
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
        return ([u'Não foi possível selecionar os eletrodutos.'], [(None, erro_amigavel(ex))])

    if not refs:
        return None

    vistos = set()
    eletrodutos = []
    for r in refs:
        el = doc.GetElement(r.ElementId)
        if el is None:
            continue
        eid = eid_value(el.Id)
        if eid not in vistos:
            vistos.add(eid)
            eletrodutos.append(el)

    if not eletrodutos:
        return None

    if usar_rede:
        eletrodutos = expandir_rede_eletrodutos(eletrodutos)

    limpar_outras = False
    outras = detectar_outras_bitolas_eletrodutos(eletrodutos, cabo['secao'])
    if outras:
        itens = [u'• {} (em {} eletroduto(s))'.format(nome, qtd_el) for nome, qtd_el, _ in outras[:8]]
        if len(outras) > 8:
            itens.append(u'• ... e mais {} bitola(s)'.format(len(outras) - 8))
        msg = (
            u'Foram encontradas outras bitolas já lançadas nos eletrodutos selecionados:\n\n'
            u'{}\n\n'
            u'Deseja apagar (zerar) essas outras bitolas antes de lançar {}?\n\n'
            u'• Sim: zera as outras bitolas e grava a nova.\n'
            u'• Não: mantém as outras e grava também a nova.\n'
            u'• Cancelar: não altera nada.'
        ).format(u'\n'.join(itens), cabo['descricao'])
        resp = forms.alert(msg, title=u'Outras bitolas encontradas', yes=True, no=True, cancel=True)
        if resp is None:
            return None
        limpar_outras = bool(resp)

    inadequados, max_ocup, lim_ref = verificar_diametro_eletrodutos(
        eletrodutos, cabo, limpar_outras=limpar_outras)
    if inadequados:
        itens_d = []
        for el, d_int, ocup_pct, lim_pct, d_rec in inadequados[:8]:
            itens_d.append(
                u'• ID {} (Ø int. {:.1f} mm): ocupação {:.1f}% > limite {:.0f}% → mín. recomendado Ø {} mm'.format(
                    eid_value(el.Id), d_int, ocup_pct, lim_pct, d_rec
                ).replace(u'.', u',')
            )
        if len(inadequados) > 8:
            itens_d.append(u'• ... e mais {} eletroduto(s)'.format(len(inadequados) - 8))
        msg_d = (
            u'Atenção (NBR 5410): {} eletroduto(s) selecionado(s) está(ão) subdimensionado(s) para {}:\n\n'
            u'{}\n\n'
            u'Deseja gravar o cabo mesmo assim?'
        ).format(len(inadequados), cabo['descricao'], u'\n'.join(itens_d))
        if not forms.alert(msg_d, title=u'Diâmetro de eletroduto insuficiente', yes=True, no=True):
            return None

    try:
        atualizados, zerados, problemas, avisos = gravar_cabo_eletrodutos(
            eletrodutos, cabo, limpar_outras=limpar_outras)
    except Exception as ex:
        return ([u'Não foi possível lançar o cabo nos eletrodutos.'], [(None, erro_amigavel(ex))])

    param_nome = _nomes_param_secao_fase_a(cabo['secao'])[0]
    linhas = [
        u'Cabo: {} ({} = {})'.format(cabo['descricao'], param_nome, cabo['qtd']),
    ]
    if cabo['tipo']:
        linhas.append(u'{}: {}'.format(PARAM_TIPO_CONDUTOR_ELETRODUTO, cabo['tipo']))
    linhas.append(u'Eletrodutos atualizados: {} de {}'.format(atualizados, len(eletrodutos)))
    if zerados > 0:
        linhas.append(u'Outras bitolas zeradas: {} campo(s)'.format(zerados))
    if not inadequados and max_ocup > 0:
        linhas.append(u'NBR 5410: diâmetro OK (ocupação máx. {:.1f}% / limite {:.0f}%)'.format(
            max_ocup, lim_ref).replace(u'.', u','))
    elif inadequados:
        linhas.append(u'NBR 5410: {} eletroduto(s) acima do limite de ocupação ({:.0f}%)'.format(
            len(inadequados), lim_ref))
    if avisos:
        linhas.append(u'Avisos do Revit: ' + u'; '.join(avisos))
    return (linhas, problemas)


def _lancar_quadro_interativo(alvo):
    """Permite escolher um ponto/face no modelo para lançar Quadro Metálico Sobrepor com dados do JSON."""
    if alvo is None:
        return None, None

    h_mm = alvo['altura_mm']
    l_mm = alvo['largura_mm']
    p_mm = alvo['profundidade_mm']

    t_fam = DB.Transaction(doc, u'{} - Carregar Família Quadro'.format(NOME_FERRAMENTA))
    t_fam.Start()
    try:
        fam = _obter_familia_quadro_sobrepor()
        sym = _obter_ou_criar_simbolo_quadro(fam, h_mm, l_mm, p_mm)
        t_fam.Commit()
    except Exception as ex:
        if t_fam.HasStarted() and not t_fam.HasEnded():
            t_fam.RollBack()
        return ([u'Não foi possível carregar a família {}.'.format(NOME_FAMILIA_QUADRO_SOBREPOR)],
                [(None, erro_amigavel(ex))]), None

    placement = getattr(fam, 'FamilyPlacementType', None)
    prompt_pt = u'Clique no local para lançar {} ({} × {} × {} mm) — ESC cancela'.format(
        alvo['nome_painel'], h_mm, l_mm, p_mm)

    pt_escolhido = None
    face_ref = None
    host_elem = None
    nivel = None
    try:
        vista_ativa = doc.ActiveView
        if hasattr(vista_ativa, 'GenLevel') and isinstance(vista_ativa.GenLevel, DB.Level):
            nivel = vista_ativa.GenLevel
    except Exception:
        nivel = None
    if nivel is None:
        nivel = _nivel_zero_projeto(None)

    try:
        if placement == DB.FamilyPlacementType.OneLevelBasedHosted:
            face_ref = uidoc.Selection.PickObject(
                UI.Selection.ObjectType.Element,
                u'Selecione a parede/hospedeiro para lançar {} (ESC cancela)'.format(alvo['nome_painel'])
            )
            host_elem = doc.GetElement(face_ref.ElementId)
            pt_escolhido = face_ref.GlobalPoint or ponto_elemento(host_elem)
        elif placement == DB.FamilyPlacementType.WorkPlaneBased:
            try:
                sp = doc.ActiveView.SketchPlane if doc.ActiveView else None
                if sp is None and nivel is not None:
                    t_sp = DB.Transaction(doc, u'Plano de Trabalho Temporário')
                    t_sp.Start()
                    plane = DB.Plane.CreateByNormalAndOrigin(DB.XYZ.BasisZ, DB.XYZ(0.0, 0.0, nivel.Elevation))
                    doc.ActiveView.SketchPlane = DB.SketchPlane.Create(doc, plane)
                    t_sp.Commit()
                pt_escolhido = uidoc.Selection.PickPoint(prompt_pt)
            except Exception:
                face_ref = uidoc.Selection.PickObject(
                    UI.Selection.ObjectType.Face,
                    u'Selecione a face (parede/piso) para lançar {} (ESC cancela)'.format(alvo['nome_painel'])
                )
                pt_escolhido = face_ref.GlobalPoint
        else:
            try:
                sp = doc.ActiveView.SketchPlane if doc.ActiveView else None
                if sp is None and nivel is not None:
                    t_sp = DB.Transaction(doc, u'Plano de Trabalho Temporário')
                    t_sp.Start()
                    plane = DB.Plane.CreateByNormalAndOrigin(DB.XYZ.BasisZ, DB.XYZ(0.0, 0.0, nivel.Elevation))
                    doc.ActiveView.SketchPlane = DB.SketchPlane.Create(doc, plane)
                    t_sp.Commit()
                pt_escolhido = uidoc.Selection.PickPoint(prompt_pt)
            except Exception:
                face_ref = uidoc.Selection.PickObject(
                    UI.Selection.ObjectType.Face,
                    u'Selecione uma face para lançar {} (ESC cancela)'.format(alvo['nome_painel'])
                )
                pt_escolhido = face_ref.GlobalPoint
    except Exception as ex:
        if OperationCanceledException is not None and isinstance(ex, OperationCanceledException):
            return None, None
        return ([u'Não foi possível selecionar o local para o quadro.'], [(None, erro_amigavel(ex))]), None

    t, avisos = transacao(u'{} - Lançar Quadro Metálico'.format(NOME_FERRAMENTA))
    t.Start()
    inst = None
    try:
        if not sym.IsActive:
            sym.Activate()
            doc.Regenerate()

        if host_elem is not None and pt_escolhido is not None:
            inst = doc.Create.NewFamilyInstance(
                pt_escolhido, sym, host_elem, nivel, DB.Structure.StructuralType.NonStructural)
        elif face_ref is not None and pt_escolhido is not None:
            try:
                inst = doc.Create.NewFamilyInstance(face_ref, pt_escolhido, DB.XYZ.BasisX, sym)
            except Exception:
                inst = doc.Create.NewFamilyInstance(face_ref, pt_escolhido, DB.XYZ.BasisZ, sym)
        elif nivel is not None and pt_escolhido is not None:
            try:
                inst = doc.Create.NewFamilyInstance(
                    pt_escolhido, sym, nivel, DB.Structure.StructuralType.NonStructural)
            except Exception:
                sp = doc.ActiveView.SketchPlane if doc.ActiveView else None
                if sp is None:
                    plane = DB.Plane.CreateByNormalAndOrigin(DB.XYZ.BasisZ, pt_escolhido)
                    sp = DB.SketchPlane.Create(doc, plane)
                inst = doc.Create.NewFamilyInstance(
                    pt_escolhido, sym, sp, DB.Structure.StructuralType.NonStructural)
        else:
            raise Exception(u'Não há nível ou plano de referência válido para posicionar o quadro.')

        dims = ((u'ALTURA', h_mm), (u'LARGURA', l_mm), (u'PROFUNDIDADE', p_mm))
        _definir_dims_em_holder(inst, dims)

        p_painel = inst.get_Parameter(DB.BuiltInParameter.RBS_ELEC_PANEL_NAME)
        if p_painel is not None and not p_painel.IsReadOnly:
            p_painel.Set(alvo['nome_painel'])

        p_desc, _ = localizar_descricao(inst, False)
        if p_desc is None:
            criar_parametro_descricao(inst)
            doc.Regenerate()
            p_desc, _ = localizar_descricao(inst, False)
        if p_desc is not None and not p_desc.IsReadOnly:
            p_desc.Set(alvo['descricao'])
        if alvo.get('modelo'):
            gravar_modelo(inst, alvo['modelo'], False, alvo['nome_painel'])

        doc.Regenerate()
        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou o lançamento do quadro.')
    except Exception as ex:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        return ([u'Não foi possível lançar o quadro no modelo.'], [(None, erro_amigavel(ex))]), None

    linhas = [
        u'Quadro lançado: {} ({})'.format(alvo['nome_painel'], NOME_FAMILIA_QUADRO_SOBREPOR),
        u'Dimensões: {} × {} × {} mm'.format(h_mm, l_mm, p_mm),
        u'Descrição do Material e Modelo preenchidos conforme o JSON.',
    ]
    if avisos.avisos:
        linhas.append(u'Avisos do Revit: ' + u'; '.join(sorted(set(avisos.avisos))))
    return (linhas, []), inst.Id


def main():
    if doc is None or doc.IsFamilyDocument:
        forms.alert(u'Abra um projeto do Revit (não uma família) para usar esta ferramenta.', exitscript=True)

    bombas = coletar_bombas()
    if not bombas:
        forms.alert(u'Nenhuma família com "bomba" no nome foi encontrada no projeto.',
                    title=u'Atenção', exitscript=True)

    # Se já houver uma bomba selecionada no modelo, a janela abre nela
    selecionados = set(eid_value(el.Id) for el in revit.get_selection().elements)
    inicial = 0
    for i, (_, el) in enumerate(bombas):
        if eid_value(el.Id) in selecionados:
            inicial = i
            break

    json_dados = None
    usar_rede = True
    resultado_inicial = None
    selecionar_quadro_id = None
    selecionar_qpbb_id = None
    while True:
        janela = Janela(
            bombas,
            inicial,
            json_dados=json_dados,
            usar_rede=usar_rede,
            resultado_inicial=resultado_inicial,
            selecionar_quadro_id=selecionar_quadro_id,
            selecionar_qpbb_id=selecionar_qpbb_id,
        )
        janela.ShowDialog()
        if janela.abrir_tabela_ao_fechar is not None:
            try:
                uidoc.ActiveView = janela.abrir_tabela_ao_fechar
            except Exception:
                pass
            break

        if janela.CmbBomba.SelectedIndex >= 0:
            inicial = janela.CmbBomba.SelectedIndex
        json_dados = getattr(janela, '_ultimo_json_dados', None)
        usar_rede = (getattr(janela, 'ChkRedeEletrodutos', None) is not None
                     and janela.ChkRedeEletrodutos.IsChecked == True)

        if getattr(janela, 'pedir_lancar_quadro', False):
            alvo_q = janela._quadro_json_selecionado()
            resultado_inicial, novo_qid = _lancar_quadro_interativo(alvo_q)
            if novo_qid is not None:
                if alvo_q is not None and alvo_q.get('tipo') == 'qpbb':
                    selecionar_qpbb_id = novo_qid
                else:
                    selecionar_quadro_id = novo_qid
            continue

        if not getattr(janela, 'pedir_eletrodutos', False):
            break

        cabo = getattr(janela, '_cabo_json', None)
        resultado_inicial = _selecionar_e_lancar_cabo_eletrodutos(cabo, usar_rede)


if __name__ == '__main__':
    main()
