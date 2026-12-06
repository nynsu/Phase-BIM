# -*- coding: utf-8 -*-
#
# Phase BIM - Diagrama Multifilar Fotovoltaico (1:1)
# Suporta Drive Solar (Bombeamento sem Baterias) e Off-Grid / Hibrido (com Banco de Baterias e Quadro de Protecao CC).
#
from __future__ import division
import codecs
import hashlib
import json
import math
import os
import re
import tempfile

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

from System.Collections.Generic import List
from System.Windows import Visibility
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

SCRIPT_DIR = os.path.dirname(__file__)
XAML_FILE = os.path.join(SCRIPT_DIR, u'ui.xaml')
FAMILIES_DIR = os.path.join(SCRIPT_DIR, u'families')

# Mapeamento (arquivo .rfa, palavras-chave para localizar sem ambiguidade no projeto)
FAMILIAS_CATALOGO = {
    'PFV': (u'FAM_PFV_Modulo.rfa', ('PFV',)),
    'BORNE': (u'FAM_Borne.rfa', ('BORNE',)),
    'DISJ': (u'FAM_Disjuntor_CC_2P.rfa', ('DISJUNTOR_CC', 'DISJUNTOR')),
    'MCCB': (u'FAM_Disjuntor_MCCB_2P.rfa', ('MCCB',)),
    'DPS': (u'FAM_DPS_Solar_CC.rfa', ('DPS',)),
    'TERRA': (u'FAM_Terra_PE.rfa', ('TERRA',)),
    'INV_BOMB': (u'FAM_Inversor_Bombeamento.rfa', ('BOMBEAMENTO', 'INVERSOR')),
    'INV_HIB': (u'FAM_Inversor_Hibrido.rfa', ('HIBRIDO',)),
    'BAT': (u'FAM_Bateria_LiFePO4.rfa', ('BATERIA',)),
    'FUS': (u'FAM_Fusivel_gPV.rfa', ('FUSIVEL',)),
}


def to_text(v):
    if v is None:
        return u''
    try:
        return unicode(v)
    except NameError:
        return str(v)


def parse_num(txt, default=None):
    t = to_text(txt).strip().replace(u',', u'.')
    if not t:
        return default
    try:
        return float(t)
    except Exception:
        return default


def fmt_br(val, casas=2):
    return (u'{:.' + to_text(casas) + u'f}').format(float(val)).replace(u'.', u',')


def fmt_num_clean(v):
    try:
        fv = float(to_text(v).strip().replace(u',', u'.'))
    except Exception:
        return to_text(v).strip()
    if abs(fv - round(fv)) < 1e-6:
        return to_text(int(round(fv)))
    return u'{:.1f}'.format(fv).replace(u'.', u',')


def mm(val):
    return DB.UnitUtils.ConvertToInternalUnits(float(val), DB.UnitTypeId.Millimeters)


def pt(x, y):
    return DB.XYZ(mm(x), mm(y), 0.0)


def sanitizar_nome_vista(nome):
    limpo = re.sub(r'[\\:\{\}\[\]\|;<>\?`~]+', u' ', to_text(nome)).strip()
    limpo = re.sub(r'\s+', u' ', limpo)
    return limpo[:60] if limpo else u'Diagrama Multifilar FV'


def _caminho_cache_json_sessao():
    titulo = to_text(getattr(doc, 'Title', u'') or u'projeto')
    digest = hashlib.md5(titulo.encode('utf-8')).hexdigest()
    return os.path.join(tempfile.gettempdir(), u'phase_bim_solar_shared_{}.json'.format(digest))


def salvar_cache_json_sessao(data, origem_nome=u''):
    caminho = _caminho_cache_json_sessao()
    try:
        payload = {'origem': to_text(origem_nome), 'data': data}
        with codecs.open(caminho, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False)
    except Exception:
        pass


def carregar_cache_json_sessao():
    caminho = _caminho_cache_json_sessao()
    if not os.path.exists(caminho):
        return None, u''
    try:
        with codecs.open(caminho, 'r', encoding='utf-8') as f:
            payload = json.load(f)
        if isinstance(payload, dict) and 'data' in payload:
            return payload.get('data'), to_text(payload.get('origem') or u'')
        if isinstance(payload, dict):
            return payload, u'EspecBomba'
    except Exception:
        pass
    return None, u''


def limpar_cache_json_sessao():
    caminho = _caminho_cache_json_sessao()
    try:
        if os.path.exists(caminho):
            os.remove(caminho)
    except Exception:
        pass


def _buscar_symbol(keywords, exclude_kw=None):
    symbols = list(
        DB.FilteredElementCollector(doc)
        .OfCategory(DB.BuiltInCategory.OST_DetailComponents)
        .OfClass(DB.FamilySymbol)
    )
    for kw in keywords:
        kw_u = kw.upper()
        for s in symbols:
            fname = to_text(s.FamilyName).upper() if s.FamilyName else u''
            if exclude_kw and exclude_kw.upper() in fname:
                continue
            if kw_u in fname:
                return s
    return None


def garantir_familias_diagrama(chaves):
    """Localiza as familias necessarias no projeto; carrega da pasta families/ se faltarem."""
    syms = {}
    faltantes = []
    exclusoes = {'DISJ': 'MCCB', 'INV_BOMB': 'HIBRIDO'}

    for key in chaves:
        rfa_file, kws = FAMILIAS_CATALOGO[key]
        s = _buscar_symbol(kws, exclude_kw=exclusoes.get(key))
        if s is not None:
            syms[key] = s
        else:
            faltantes.append((key, rfa_file, kws))

    if faltantes:
        t_load = DB.Transaction(doc, u'Carregar Famílias 2D - Diagrama FV')
        t_load.Start()
        try:
            for key, rfa_file, kws in faltantes:
                rfa_path = os.path.join(FAMILIES_DIR, rfa_file)
                if not os.path.exists(rfa_path):
                    raise Exception(u'Família não encontrada na extensão: {}'.format(rfa_path))
                ref_fam = clr.Reference[DB.Family]()
                if not doc.LoadFamily(rfa_path, ref_fam):
                    s = _buscar_symbol(kws, exclude_kw=exclusoes.get(key))
                    if s is None:
                        raise Exception(u'Não foi possível carregar a família {}.'.format(rfa_file))
                    syms[key] = s
                else:
                    fam = ref_fam.Value
                    sym_ids = list(fam.GetFamilySymbolIds())
                    if not sym_ids:
                        raise Exception(u'A família {} não possui tipos.'.format(rfa_file))
                    syms[key] = doc.GetElement(sym_ids[0])
            t_load.Commit()
        except Exception:
            if t_load.HasStarted() and not t_load.HasEnded():
                t_load.RollBack()
            raise
    return syms


def gerar_diagrama_fv(params):
    eh_hibrido = (params['modo'] == 'off-grid')
    chaves = ['PFV', 'BORNE', 'DISJ', 'DPS', 'TERRA']
    if eh_hibrido:
        chaves += ['INV_HIB', 'BAT', 'MCCB']
    else:
        chaves += ['INV_BOMB']
    if params['n_strings'] >= 3:
        chaves.append('FUS')

    syms = garantir_familias_diagrama(chaves)
    nome_vista = sanitizar_nome_vista(params['nome_vista'])

    vista = None
    criada_agora = False
    for vd in DB.FilteredElementCollector(doc).OfClass(DB.ViewDrafting):
        try:
            if not vd.IsTemplate and to_text(vd.Name).strip().lower() == nome_vista.lower():
                vista = vd
                break
        except Exception:
            pass

    t = DB.Transaction(doc, u'Gerar Diagrama Multifilar FV (1:1)')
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
            for cls in (DB.TextNote, DB.FamilyInstance, DB.CurveElement):
                for el_old in list(DB.FilteredElementCollector(doc, vista.Id).OfClass(cls)):
                    try:
                        doc.Delete(el_old.Id)
                    except Exception:
                        pass

        try:
            vista.Scale = 1
        except Exception:
            pass

        for s in syms.values():
            if not s.IsActive:
                s.Activate()
        doc.Regenerate()

        def draw_line(x1, y1, x2, y2, line_style=None):
            p1, p2 = pt(x1, y1), pt(x2, y2)
            if p1.DistanceTo(p2) < mm(1.0):
                return None
            dc = doc.Create.NewDetailCurve(vista, DB.Line.CreateBound(p1, p2))
            if line_style is not None:
                dc.LineStyle = line_style
            return dc

        def draw_circle(cx, cy, r, line_style=None):
            c = pt(cx, cy)
            rad = mm(r)
            for a1, a2 in ((0.0, math.pi), (math.pi, 2.0 * math.pi)):
                dc = doc.Create.NewDetailCurve(
                    vista, DB.Arc.Create(c, rad, a1, a2, DB.XYZ.BasisX, DB.XYZ.BasisY)
                )
                if line_style is not None:
                    dc.LineStyle = line_style

        def draw_rect(x1, y1, x2, y2, line_style=None):
            draw_line(x1, y1, x2, y1, line_style)
            draw_line(x2, y1, x2, y2, line_style)
            draw_line(x2, y2, x1, y2, line_style)
            draw_line(x1, y2, x1, y1, line_style)

        def get_dashed_pattern(name=u'PFV_Tracejado', dash_mm=5.0, gap_mm=3.0):
            for lp in DB.FilteredElementCollector(doc).OfClass(DB.LinePatternElement):
                if to_text(lp.Name) == name:
                    return lp.Id
            try:
                lp = DB.LinePattern(name)
                segs = List[DB.LinePatternSegment]()
                segs.Add(DB.LinePatternSegment(DB.LinePatternSegmentType.Dash, mm(dash_mm)))
                segs.Add(DB.LinePatternSegment(DB.LinePatternSegmentType.Space, mm(gap_mm)))
                lp.SetSegments(segs)
                return DB.LinePatternElement.Create(doc, lp).Id
            except Exception:
                return None

        def get_line_style(name, r, g, b, weight=3, lp_id=None):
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

        def get_text_type(type_name, size_mm, bold=False):
            all_types = list(DB.FilteredElementCollector(doc).OfClass(DB.TextNoteType))
            target = None
            for tt in all_types:
                p_n = tt.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
                if p_n is not None and to_text(p_n.AsString()) == type_name:
                    target = tt
                    break
            if target is None:
                target = all_types[0].Duplicate(type_name)
            for bip, val in (
                (DB.BuiltInParameter.TEXT_SIZE, mm(size_mm)),
                (DB.BuiltInParameter.TEXT_BACKGROUND, 1),
                (DB.BuiltInParameter.TEXT_STYLE_BOLD, 1 if bold else 0),
                (DB.BuiltInParameter.TEXT_WIDTH_SCALE, 1.0),
                (DB.BuiltInParameter.TEXT_FONT, 'Arial'),
            ):
                p = target.get_Parameter(bip)
                if p is not None and not p.IsReadOnly:
                    p.Set(val)
            return target.Id

        def make_opts(tt_id, align=DB.HorizontalTextAlignment.Left, rot_rad=0.0):
            o = DB.TextNoteOptions(tt_id)
            o.HorizontalAlignment = align
            if rot_rad:
                o.Rotation = rot_rad
            return o

        def apply_formatting(tn, bold_first_line=False, token_sub_list=None):
            try:
                ft = tn.GetFormattedText()
                plain = ft.GetPlainText()
                changed = False
                if bold_first_line and plain:
                    lines = plain.splitlines()
                    if lines and len(lines[0]) > 0:
                        ft.SetBoldStatus(DB.TextRange(0, len(lines[0])), True)
                        changed = True
                if token_sub_list:
                    for token, sub_start_offset, sub_len in token_sub_list:
                        pos = plain.find(token)
                        while pos != -1:
                            ft.SetSubscriptStatus(DB.TextRange(pos + sub_start_offset, sub_len), True)
                            changed = True
                            pos = plain.find(token, pos + len(token))
                if changed:
                    tn.SetFormattedText(ft)
            except Exception:
                pass

        def bb_y_mm(tn):
            bb = tn.get_BoundingBox(vista)
            if bb is None:
                return None
            return ((bb.Min.Y / mm(1.0)) + 1.0, (bb.Max.Y / mm(1.0)) - 1.0)

        lp_dash_id = get_dashed_pattern()
        ls_pos = get_line_style(u'PFV_Cabo_Positivo', 220, 20, 20, weight=3)
        ls_neg = get_line_style(u'PFV_Cabo_Negativo', 15, 15, 15, weight=3)
        ls_pe = get_line_style(u'PFV_Cabo_Terra_PE', 0, 155, 50, weight=3)
        ls_quadro = get_line_style(u'PFV_Quadro_StringBox', 70, 70, 70, weight=2, lp_id=lp_dash_id)
        ls_chamada = get_line_style(u'PFV_Linha_Chamada', 95, 95, 95, weight=1)
        ls_ca = get_line_style(u'PFV_Cabo_CA_Bomba', 30, 90, 200, weight=3)

        tt_num = get_text_type(u'PFV_Numero_5mm', 5.0, bold=True)
        tt_tit_pfv = get_text_type(u'PFV_Titulo_3.8mm', 3.8, bold=True)
        tt_destaque = get_text_type(u'PFV_Destaque_4.4mm', 4.4, bold=True)
        tt_spec = get_text_type(u'PFV_Spec_3.4mm', 3.4, bold=False)
        tt_cabo = get_text_type(u'PFV_Cabo_3.0mm', 3.0, bold=False)

        opts_num = make_opts(tt_num, DB.HorizontalTextAlignment.Center)
        opts_tit_pfv = make_opts(tt_tit_pfv, DB.HorizontalTextAlignment.Center)
        opts_dest_l = make_opts(tt_destaque, DB.HorizontalTextAlignment.Left)
        opts_spec_l = make_opts(tt_spec, DB.HorizontalTextAlignment.Left)
        opts_spec_r = make_opts(tt_spec, DB.HorizontalTextAlignment.Right)
        opts_spec_c = make_opts(tt_spec, DB.HorizontalTextAlignment.Center)
        opts_cabo_l = make_opts(tt_cabo, DB.HorizontalTextAlignment.Left)
        opts_cabo_r = make_opts(tt_cabo, DB.HorizontalTextAlignment.Right)
        opts_cabo_v = make_opts(tt_cabo, DB.HorizontalTextAlignment.Center, rot_rad=math.pi / 2.0)

        centered_texts = []
        # Lista de blocos com colchete ajustado apos Regenerate:
        # ('right_bracket', tn, x_brk, y_mid, x_target_or_None) ou ('left_bracket', tn, x_brk, y_mid)
        auto_brackets = []

        n_placas = params['n_placas']
        n_strings = params['n_strings']
        vmp_arranjo = params['vmp_arranjo']
        voc_arranjo = params['voc_arranjo']
        isc_arranjo = params['isc_arranjo']
        pot_kwp = params['pot_kwp']
        cabo_secao = params['cabo_secao']

        w_mod = 40.0
        h_mod = 70.0
        step_x = w_mod + 8.0
        ox, oy = 0.0, 0.0

        # ======================================================================
        # 1. ARRANJO DE PLACAS PFV
        # ======================================================================
        y_serie = oy - 6.0
        y_pe_bus = oy - 12.0
        for i in range(n_placas):
            cx = ox + i * step_x
            cy = oy
            inst = doc.Create.NewFamilyInstance(pt(cx, cy), syms['PFV'], vista)
            p_num = inst.LookupParameter('Numero_Modulo')
            if p_num is not None and not p_num.IsReadOnly:
                p_num.Set(to_text(i + 1))

            tn_n = DB.TextNote.Create(doc, vista.Id, pt(cx, cy + 56.0), to_text(i + 1), opts_num)
            centered_texts.append((tn_n, cx, cy + 56.0))

            tn_t = DB.TextNote.Create(doc, vista.Id, pt(cx, cy + h_mod + 5.0), u'PFV', opts_tit_pfv)
            centered_texts.append((tn_t, cx, cy + h_mod + 5.0))

            if i < n_placas - 1:
                x_out_neg = cx + 12.0
                x_in_pos = (cx + step_x) - 12.0
                draw_line(x_out_neg, cy, x_out_neg, y_serie, ls_neg)
                draw_line(x_out_neg, y_serie, x_in_pos, y_serie, ls_neg)
                draw_line(x_in_pos, y_serie, x_in_pos, cy, ls_neg)

            draw_line(cx, cy, cx, y_pe_bus, ls_pe)

        x_pe_right = ox + (n_placas - 1) * step_x + 36.0
        draw_line(ox, y_pe_bus, x_pe_right, y_pe_bus, ls_pe)
        draw_line(x_pe_right, y_pe_bus, x_pe_right, y_pe_bus - 6.0, ls_pe)
        doc.Create.NewFamilyInstance(pt(x_pe_right, y_pe_bus - 6.0), syms['TERRA'], vista)

        txt_arranjo = (
            u'{}S{}P\n'
            u'VMP = {} Vcc\n'
            u'VOC = {} Vcc\n'
            u'ISC = {} A\n'
            u'Potência = {} kWp'
        ).format(n_placas, n_strings, fmt_br(vmp_arranjo), fmt_br(voc_arranjo), fmt_br(isc_arranjo), fmt_br(pot_kwp))
        tn_arr = DB.TextNote.Create(doc, vista.Id, pt(ox - 28.0, h_mod + 2.0), txt_arranjo, opts_spec_r)
        apply_formatting(tn_arr, bold_first_line=True, token_sub_list=[
            (u'VMP =', 1, 2), (u'VOC =', 1, 2), (u'ISC =', 1, 2),
        ])

        draw_line(x_pe_right, y_pe_bus, x_pe_right + 10.0, h_mod - 4.0, ls_chamada)
        draw_line(x_pe_right + 10.0, h_mod - 4.0, x_pe_right + 14.0, h_mod - 4.0, ls_chamada)
        cabo_pe = to_text(params.get('cabo_pe_mm2') or u'').strip()
        txt_equipot = (
            u'EQUIPOTENCIALIZAR AS ESTRUTURAS\nMETÁLICAS DOS MÓDULOS FOTOVOLTAICOS\n'
            u'AO SISTEMA DE ATERRAMENTO (CABO {} mm²),\nCONFORME PROJETO.'.format(cabo_pe)
            if cabo_pe else
            u'EQUIPOTENCIALIZAR AS ESTRUTURAS\nMETÁLICAS DOS MÓDULOS FOTOVOLTAICOS\n'
            u'AO SISTEMA DE ATERRAMENTO,\nCONFORME PROJETO.'
        )
        DB.TextNote.Create(
            doc, vista.Id, pt(x_pe_right + 16.0, h_mod + 2.0),
            txt_equipot,
            opts_spec_l
        )

        # ======================================================================
        # 2. STRING BOX CC
        # ======================================================================
        x_mid = ox + ((n_placas - 1) * step_x) / 2.0
        x_axis = x_mid - 20.0
        x_pos_bus = x_axis - 12.0
        x_neg_bus = x_axis + 12.0

        y_route = -28.0
        y_box_top = -62.0
        y_box_bot = -182.0
        x_box_l = x_axis - 104.0
        x_box_r = x_axis + 154.0

        draw_rect(x_box_l, y_box_bot, x_box_r, y_box_top, ls_quadro)
        DB.TextNote.Create(doc, vista.Id, pt(x_box_l, y_box_top + 7.5), u'STRING BOX CC', opts_dest_l)

        y_borne = y_box_top - 10.0
        r_borne = 2.0
        x_pv_pos = ox - 12.0
        draw_line(x_pv_pos, oy, x_pv_pos, y_route, ls_pos)
        draw_line(x_pv_pos, y_route, x_pos_bus, y_route, ls_pos)
        draw_line(x_pos_bus, y_route, x_pos_bus, y_borne + r_borne, ls_pos)

        x_pv_neg = ox + (n_placas - 1) * step_x + 12.0
        draw_line(x_pv_neg, oy, x_pv_neg, y_route, ls_neg)
        draw_line(x_pv_neg, y_route, x_neg_bus, y_route, ls_neg)
        draw_line(x_neg_bus, y_route, x_neg_bus, y_borne + r_borne, ls_neg)

        tn_c1 = DB.TextNote.Create(doc, vista.Id, pt(x_pos_bus - 4.5, -45.0), cabo_secao, opts_cabo_v)
        centered_texts.append((tn_c1, x_pos_bus - 4.5, -45.0))
        tn_c2 = DB.TextNote.Create(doc, vista.Id, pt(x_neg_bus + 4.5, -45.0), cabo_secao, opts_cabo_v)
        centered_texts.append((tn_c2, x_neg_bus + 4.5, -45.0))

        doc.Create.NewFamilyInstance(pt(x_pos_bus, y_borne), syms['BORNE'], vista)
        doc.Create.NewFamilyInstance(pt(x_neg_bus, y_borne), syms['BORNE'], vista)
        DB.TextNote.Create(doc, vista.Id, pt(x_pos_bus - 5.0, y_borne + 2.5), u'+', opts_cabo_r)
        DB.TextNote.Create(doc, vista.Id, pt(x_neg_bus + 5.0, y_borne + 2.5), u'-', opts_cabo_l)

        y_disj_bot = -125.0
        y_disj_top = y_disj_bot + 30.0
        y_disj_mid = (y_disj_bot + y_disj_top) / 2.0
        inst_disj = doc.Create.NewFamilyInstance(pt(x_axis, y_disj_bot), syms['DISJ'], vista)
        p_du = inst_disj.LookupParameter('Tensao_Nominal_Vcc')
        if p_du is not None and not p_du.IsReadOnly:
            p_du.Set(params['disj_un'])
        p_di = inst_disj.LookupParameter('Corrente_Nominal_A')
        if p_di is not None and not p_di.IsReadOnly:
            p_di.Set(params['disj_in'])

        # Se >= 3 strings, insere fusiveis gPV entre bornes e disjuntor (NBR 16690)
        if 'FUS' in syms:
            y_fus_c = (y_borne - r_borne + y_disj_top) / 2.0
            doc.Create.NewFamilyInstance(pt(x_pos_bus, y_fus_c), syms['FUS'], vista)
            doc.Create.NewFamilyInstance(pt(x_neg_bus, y_fus_c), syms['FUS'], vista)
            draw_line(x_pos_bus, y_borne - r_borne, x_pos_bus, y_fus_c + 10.0, ls_pos)
            draw_line(x_pos_bus, y_fus_c - 10.0, x_pos_bus, y_disj_top, ls_pos)
            draw_line(x_neg_bus, y_borne - r_borne, x_neg_bus, y_fus_c + 10.0, ls_neg)
            draw_line(x_neg_bus, y_fus_c - 10.0, x_neg_bus, y_disj_top, ls_neg)
        else:
            draw_line(x_pos_bus, y_borne - r_borne, x_pos_bus, y_disj_top, ls_pos)
            draw_line(x_neg_bus, y_borne - r_borne, x_neg_bus, y_disj_top, ls_neg)

        x_brk_d = x_axis - 30.0
        txt_disj = (
            u'DISJUNTOR FV\n'
            u'CC - 2 POLOS\n'
            u'UE \u2265 {}\n'
            u'IN = {}\n'
            u'ICU \u2265 {}'
        ).format(params['disj_un'], params['disj_in'], params['disj_icu'])
        tn_disj = DB.TextNote.Create(doc, vista.Id, pt(x_brk_d - 42.0, y_disj_top), txt_disj, opts_spec_l)
        apply_formatting(tn_disj, bold_first_line=True, token_sub_list=[
            (u'UE ', 1, 1), (u'IN =', 1, 1), (u'ICU ', 1, 2),
        ])
        auto_brackets.append(('right_align_left', tn_disj, x_brk_d, y_disj_mid, x_axis - 18.0))

        x_dps_pe = x_axis + 82.0
        y_dps_c = -145.0
        doc.Create.NewFamilyInstance(pt(x_dps_pe, y_dps_c), syms['DPS'], vista)
        draw_line(x_pos_bus, y_dps_c + 5.5, x_dps_pe - 30.0, y_dps_c + 5.5, ls_pos)
        draw_line(x_neg_bus, y_dps_c - 5.5, x_dps_pe - 30.0, y_dps_c - 5.5, ls_neg)
        draw_circle(x_pos_bus, y_dps_c + 5.5, 0.9, ls_pos)
        draw_circle(x_neg_bus, y_dps_c - 5.5, 0.9, ls_neg)

        x_brk_dps = x_dps_pe - 22.0
        txt_dps = (
            u'DPS FV TIPO 2\n'
            u'UCPV \u2265 {}\n'
            u'IN \u2265 {}\n'
            u'IMAX \u2265 {}'
        ).format(params['dps_un'], params['dps_in'], params['dps_imax'])
        tn_dps = DB.TextNote.Create(doc, vista.Id, pt(x_brk_dps + 4.0, y_dps_c + 44.0), txt_dps, opts_spec_l)
        apply_formatting(tn_dps, bold_first_line=True, token_sub_list=[
            (u'UCPV ', 1, 3), (u'IN ', 1, 1), (u'IMAX ', 1, 3),
        ])

        x_pe_box = x_axis + 132.0
        y_pe_box_top = y_dps_c + 12.0
        y_pe_box_bot = -198.0
        draw_line(x_pe_box, y_pe_box_top, x_pe_box, y_pe_box_bot, ls_pe)
        draw_line(x_dps_pe, y_dps_c, x_pe_box, y_dps_c, ls_pe)
        draw_circle(x_pe_box, y_dps_c, 0.9, ls_pe)
        doc.Create.NewFamilyInstance(pt(x_pe_box, y_pe_box_bot), syms['TERRA'], vista)

        y_cu_shelf = y_box_bot + 4.0
        draw_line(x_pe_box, y_cu_shelf + 6.0, x_pe_box - 6.0, y_cu_shelf, ls_chamada)
        draw_line(x_pe_box - 6.0, y_cu_shelf, x_pe_box - 52.0, y_cu_shelf, ls_chamada)
        tn_cu = DB.TextNote.Create(
            doc, vista.Id, pt(x_pe_box - 7.0, y_cu_shelf + 15.5),
            u'BARRAMENTO PE\nCOBRE ELETROLÍTICO\n1/2" × 1/8"',
            opts_cabo_r
        )
        apply_formatting(tn_cu, bold_first_line=True)

        DB.TextNote.Create(
            doc, vista.Id, pt(x_pe_box, y_pe_box_bot - 15.0),
            u'VAI PARA A MALHA\nDE ATERRAMENTO',
            opts_spec_c
        )

        # ======================================================================
        # 3. INVERSOR + SAIDA CA (+ QUADRO DA BATERIA E BANCO SE OFF-GRID/HIBRIDO)
        # ======================================================================
        y_inv_top = -210.0

        # Cabos (+) e (-) descendo da String Box para o topo do Inversor
        draw_line(x_pos_bus, y_disj_bot, x_pos_bus, y_inv_top, ls_pos)
        draw_line(x_neg_bus, y_disj_bot, x_neg_bus, y_inv_top, ls_neg)
        tn_c3 = DB.TextNote.Create(doc, vista.Id, pt(x_pos_bus - 4.5, -196.0), cabo_secao, opts_cabo_v)
        centered_texts.append((tn_c3, x_pos_bus - 4.5, -196.0))
        tn_c4 = DB.TextNote.Create(doc, vista.Id, pt(x_neg_bus + 4.5, -196.0), cabo_secao, opts_cabo_v)
        centered_texts.append((tn_c4, x_neg_bus + 4.5, -196.0))

        if not eh_hibrido:
            # --- MODO DRIVE SOLAR (BOMBEAMENTO) ---
            doc.Create.NewFamilyInstance(pt(x_axis, y_inv_top), syms['INV_BOMB'], vista)

            y_pe_inv_route = -190.0
            draw_line(x_pe_box, y_pe_inv_route, x_axis + 26.0, y_pe_inv_route, ls_pe)
            draw_line(x_axis + 26.0, y_pe_inv_route, x_axis + 26.0, y_inv_top, ls_pe)
            draw_circle(x_pe_box, y_pe_inv_route, 0.9, ls_pe)

            x_inv_r = x_axis + 36.0
            if params['fases_saida'] == 1:
                fases = ((u'F', -28.0), (u'N', -40.0))
                y_brk_top, y_brk_bot, y_brk_mid = -27.0, -41.0, -34.0
            else:
                fases = ((u'U', -26.0), (u'V', -34.0), (u'W', -42.0))
                y_brk_top, y_brk_bot, y_brk_mid = -25.0, -43.0, -34.0
            for flabel, yo in fases:
                draw_line(x_inv_r, y_inv_top + yo, x_inv_r + 50.0, y_inv_top + yo, ls_ca)
                DB.TextNote.Create(doc, vista.Id, pt(x_inv_r + 5.0, y_inv_top + yo + 4.5), flabel, opts_cabo_l)

            x_brk_b = x_inv_r + 52.0
            x_brk_b2 = x_brk_b + 8.0
            draw_line(x_brk_b, y_inv_top + y_brk_bot, x_brk_b, y_inv_top + y_brk_top, ls_chamada)
            draw_line(x_brk_b - 2.5, y_inv_top + y_brk_top, x_brk_b, y_inv_top + y_brk_top, ls_chamada)
            draw_line(x_brk_b - 2.5, y_inv_top + y_brk_bot, x_brk_b, y_inv_top + y_brk_bot, ls_chamada)
            draw_line(x_brk_b, y_inv_top + y_brk_mid, x_brk_b2, y_inv_top + y_brk_mid, ls_chamada)

            tn_saida = DB.TextNote.Create(doc, vista.Id, pt(x_brk_b2 + 4.0, y_inv_top + y_brk_mid), params['bomba_bloco_txt'], opts_spec_l)
            apply_formatting(tn_saida, bold_first_line=True)
            auto_brackets.append(('left', tn_saida, x_brk_b2, y_inv_top + y_brk_mid, None))

            y_inv_lead = y_inv_top - 32.0
            x_brk_inv = x_axis - 52.0
            draw_circle(x_axis - 36.0, y_inv_lead, 1.4, ls_chamada)
            draw_line(x_axis - 37.4, y_inv_lead, x_brk_inv, y_inv_lead, ls_chamada)
            tn_inv = DB.TextNote.Create(doc, vista.Id, pt(x_brk_inv - 4.0, y_inv_lead), params['inv_desc'], opts_spec_r)
            apply_formatting(tn_inv, bold_first_line=True)
            auto_brackets.append(('right', tn_inv, x_brk_inv, y_inv_lead, None))

        else:
            # --- MODO OFF-GRID / HIBRIDO COM BATERIA + QUADRO DE PROTECAO DA BATERIA ---
            doc.Create.NewFamilyInstance(pt(x_axis, y_inv_top), syms['INV_HIB'], vista)
            y_inv_bot = y_inv_top - 84.0  # altura da familia FAM_Inversor_Hibrido

            # PE do inversor hibrido (x_axis + 30)
            y_pe_inv_route = -190.0
            draw_line(x_pe_box, y_pe_inv_route, x_axis + 30.0, y_pe_inv_route, ls_pe)
            draw_line(x_axis + 30.0, y_pe_inv_route, x_axis + 30.0, y_inv_top, ls_pe)
            draw_circle(x_pe_box, y_pe_inv_route, 0.9, ls_pe)

            # Saida CA do inversor hibrido a direita (x = x_axis + 42)
            x_inv_r = x_axis + 42.0
            rede_ca_u = params['hib_rede_ca'].upper()
            if u'TRIF' in rede_ca_u:
                fases_ca = ((u'R', -28.0), (u'S', -36.0), (u'T', -44.0), (u'N', -52.0))
                y_ca_top, y_ca_bot, y_ca_mid = -27.0, -53.0, -40.0
            elif u'BIF' in rede_ca_u:
                fases_ca = ((u'F1', -28.0), (u'F2', -36.0), (u'N', -44.0))
                y_ca_top, y_ca_bot, y_ca_mid = -27.0, -45.0, -36.0
            else:
                fases_ca = ((u'F', -28.0), (u'N', -36.0), (u'PE', -44.0))
                y_ca_top, y_ca_bot, y_ca_mid = -27.0, -45.0, -36.0

            for flabel, yo in fases_ca:
                ls_f = ls_pe if flabel == u'PE' else ls_ca
                draw_line(x_inv_r, y_inv_top + yo, x_inv_r + 48.0, y_inv_top + yo, ls_f)
                DB.TextNote.Create(doc, vista.Id, pt(x_inv_r + 5.0, y_inv_top + yo + 4.5), flabel, opts_cabo_l)

            x_brk_ca = x_inv_r + 50.0
            x_brk_ca2 = x_brk_ca + 8.0
            draw_line(x_brk_ca, y_inv_top + y_ca_bot, x_brk_ca, y_inv_top + y_ca_top, ls_chamada)
            draw_line(x_brk_ca - 2.5, y_inv_top + y_ca_top, x_brk_ca, y_inv_top + y_ca_top, ls_chamada)
            draw_line(x_brk_ca - 2.5, y_inv_top + y_ca_bot, x_brk_ca, y_inv_top + y_ca_bot, ls_chamada)
            draw_line(x_brk_ca, y_inv_top + y_ca_mid, x_brk_ca2, y_inv_top + y_ca_mid, ls_chamada)

            txt_ca = (
                u'SAÍDA CA — QGBT / CARGAS\n'
                u'{}\n'
                u'Disjuntor CA: {} A\n'
                u'Cabos: {}'
            ).format(params['hib_rede_ca'], params['hib_disj_ca'], params['hib_cabo_ca'])
            tn_ca = DB.TextNote.Create(doc, vista.Id, pt(x_brk_ca2 + 4.0, y_inv_top + y_ca_mid), txt_ca, opts_spec_l)
            apply_formatting(tn_ca, bold_first_line=True)
            auto_brackets.append(('left', tn_ca, x_brk_ca2, y_inv_top + y_ca_mid, None))

            # Chamada do Inversor Hibrido a esquerda
            y_inv_lead = y_inv_top - 42.0
            x_brk_inv = x_axis - 56.0
            draw_circle(x_axis - 42.0, y_inv_lead, 1.4, ls_chamada)
            draw_line(x_axis - 43.4, y_inv_lead, x_brk_inv, y_inv_lead, ls_chamada)
            inv_h_linhas = [
                u'INVERSOR SOLAR HÍBRIDO',
                u'Off-Grid • {} kW • {} Vcc'.format(params['hib_pot_kw'], params['bat_tensao']),
                u'{}'.format(params['hib_rede_ca']),
            ]
            hib_mod = params.get('hib_modelo') or u''
            if hib_mod:
                if u'equivalente' not in hib_mod.lower():
                    inv_h_linhas.append(u'{} (ou equivalente)'.format(hib_mod))
                else:
                    inv_h_linhas.append(hib_mod)
            txt_inv_h = u'\n'.join(inv_h_linhas)
            tn_inv = DB.TextNote.Create(doc, vista.Id, pt(x_brk_inv - 4.0, y_inv_lead), txt_inv_h, opts_spec_r)
            apply_formatting(tn_inv, bold_first_line=True)
            auto_brackets.append(('right', tn_inv, x_brk_inv, y_inv_lead, None))

            # --- QPBB - QUADRO DE PROTECAO DA BATERIA (MCCB) ---
            y_qbat_top = y_inv_bot - 26.0   # -320.0
            y_qbat_bot = y_qbat_top - 66.0  # -386.0
            x_qbat_l = x_axis - 124.0
            x_qbat_r = x_axis + 40.0
            draw_rect(x_qbat_l, y_qbat_bot, x_qbat_r, y_qbat_top, ls_quadro)
            DB.TextNote.Create(doc, vista.Id, pt(x_qbat_l, y_qbat_top + 7.5), u'QPBB', opts_dest_l)

            # MCCB CC Bipolar (altura 38 mm)
            y_mccb_bot = y_qbat_top - 52.0  # -368.0
            y_mccb_top = y_mccb_bot + 38.0  # -330.0
            y_mccb_mid = (y_mccb_bot + y_mccb_top) / 2.0
            inst_mccb = doc.Create.NewFamilyInstance(pt(x_axis, y_mccb_bot), syms['MCCB'], vista)
            p_mu = inst_mccb.LookupParameter('Tensao_Nominal_Vcc')
            if p_mu is not None and not p_mu.IsReadOnly:
                p_mu.Set(u'{} Vcc'.format(params['bat_tensao']))
            p_mi = inst_mccb.LookupParameter('Corrente_Nominal_A')
            if p_mi is not None and not p_mi.IsReadOnly:
                p_mi.Set(u'{} A'.format(params['bat_mccb_a']))

            # Cabos (+) e (-) do Inversor ate o MCCB + bitola do cabo da bateria
            draw_line(x_pos_bus, y_inv_bot, x_pos_bus, y_mccb_top, ls_pos)
            draw_line(x_neg_bus, y_inv_bot, x_neg_bus, y_mccb_top, ls_neg)
            y_cbat_lbl = (y_inv_bot + y_qbat_top) / 2.0
            cabo_bat_lbl = u'{} mm²'.format(params['bat_cabo_mm2'])
            tn_cb1 = DB.TextNote.Create(doc, vista.Id, pt(x_pos_bus - 4.5, y_cbat_lbl), cabo_bat_lbl, opts_cabo_v)
            centered_texts.append((tn_cb1, x_pos_bus - 4.5, y_cbat_lbl))
            tn_cb2 = DB.TextNote.Create(doc, vista.Id, pt(x_neg_bus + 4.5, y_cbat_lbl), cabo_bat_lbl, opts_cabo_v)
            centered_texts.append((tn_cb2, x_neg_bus + 4.5, y_cbat_lbl))

            # Especificacao do MCCB a esquerda com colchete ']'
            x_brk_m = x_axis - 32.0
            txt_mccb = (
                u'DISJUNTOR BATERIA (MCCB)\n'
                u'CC - 2 POLOS\n'
                u'UE \u2265 {} Vcc\n'
                u'IN = {} A'
            ).format(params['bat_tensao'], params['bat_mccb_a'])
            tn_mccb = DB.TextNote.Create(doc, vista.Id, pt(x_brk_m - 45.0, y_mccb_top), txt_mccb, opts_spec_l)
            apply_formatting(tn_mccb, bold_first_line=True, token_sub_list=[
                (u'UE ', 1, 1), (u'IN =', 1, 1),
            ])
            auto_brackets.append(('right_align_left', tn_mccb, x_brk_m, y_mccb_mid, x_axis - 21.0))

            # --- BANCO DE BATERIAS LiFePO4 (1s x Np em paralelo) ---
            n_bat = max(1, params['bat_qtd'])
            step_bat = 52.0
            y_bat_top = y_qbat_bot - 30.0  # -432.0
            x_bat_first = x_axis - ((n_bat - 1) * step_bat) / 2.0

            y_bus_bat_pos = y_bat_top + 14.0
            y_bus_bat_neg = y_bat_top + 7.0

            # Descida do MCCB ate os barramentos do banco de baterias
            draw_line(x_pos_bus, y_mccb_bot, x_pos_bus, y_bus_bat_pos, ls_pos)
            draw_line(x_neg_bus, y_mccb_bot, x_neg_bus, y_bus_bat_neg, ls_neg)

            x_bat_pos_list = []
            x_bat_neg_list = []
            for bi in range(n_bat):
                bx = x_bat_first + bi * step_bat
                inst_b = doc.Create.NewFamilyInstance(pt(bx, y_bat_top), syms['BAT'], vista)
                p_bn = inst_b.LookupParameter('Numero_Bateria')
                if p_bn is not None and not p_bn.IsReadOnly:
                    p_bn.Set(u'B{}'.format(bi + 1))

                tn_bn = DB.TextNote.Create(doc, vista.Id, pt(bx, y_bat_top - 48.0), u'B{}'.format(bi + 1), opts_tit_pfv)
                centered_texts.append((tn_bn, bx, y_bat_top - 48.0))

                bx_p = bx - 12.0
                bx_n = bx + 12.0
                x_bat_pos_list.append(bx_p)
                x_bat_neg_list.append(bx_n)
                draw_line(bx_p, y_bat_top, bx_p, y_bus_bat_pos, ls_pos)
                draw_line(bx_n, y_bat_top, bx_n, y_bus_bat_neg, ls_neg)

            # Barramentos horizontais (+) e (-) interligando as baterias em paralelo
            x_bp_min = min(min(x_bat_pos_list), x_pos_bus)
            x_bp_max = max(max(x_bat_pos_list), x_pos_bus)
            draw_line(x_bp_min, y_bus_bat_pos, x_bp_max, y_bus_bat_pos, ls_pos)
            draw_circle(x_pos_bus, y_bus_bat_pos, 0.9, ls_pos)

            x_bn_min = min(min(x_bat_neg_list), x_neg_bus)
            x_bn_max = max(max(x_bat_neg_list), x_neg_bus)
            draw_line(x_bn_min, y_bus_bat_neg, x_bn_max, y_bus_bat_neg, ls_neg)
            draw_circle(x_neg_bus, y_bus_bat_neg, 0.9, ls_neg)

            # Bloco tecnico do Banco de Baterias a esquerda
            cap_total_ah = n_bat * params['bat_ah_num']
            cap_total_kwh = (cap_total_ah * params['bat_tensao_num']) / 1000.0
            dod_pct = params.get('bat_dod_pct') or 80.0
            cap_util_kwh = cap_total_kwh * (dod_pct / 100.0)
            bat_linhas = [
                u'BANCO DE BATERIAS LiFePO4',
                u'Associação: 1s × {}p ({} Vcc)'.format(n_bat, params['bat_tensao']),
                u'Capacidade: {} Ah | {} kWh ({} kWh - {}% DoD)'.format(
                    fmt_num_clean(cap_total_ah), fmt_br(cap_total_kwh), fmt_br(cap_util_kwh), fmt_num_clean(dod_pct)),
            ]
            if params['bat_modelo']:
                bat_linhas.append(u'{} (ou equivalente)'.format(params['bat_modelo']))
            x_brk_bat_txt = x_bat_first - 34.0
            y_bat_mid = y_bat_top - 27.0
            draw_line(x_brk_bat_txt, y_bat_mid, x_bat_first - 22.0, y_bat_mid, ls_chamada)
            tn_bat_info = DB.TextNote.Create(doc, vista.Id, pt(x_brk_bat_txt - 4.0, y_bat_mid), u'\n'.join(bat_linhas), opts_spec_r)
            apply_formatting(tn_bat_info, bold_first_line=True)
            auto_brackets.append(('right', tn_bat_info, x_brk_bat_txt, y_bat_mid, None))

        # ======================================================================
        # 4. CENTRALIZACAO E COLCHETES AJUSTADOS PELO BOUNDINGBOX REAL
        # ======================================================================
        doc.Regenerate()
        for tn, tx_mm, ty_mm in centered_texts:
            bb = tn.get_BoundingBox(vista)
            if bb is not None:
                dx = mm(tx_mm) - (bb.Min.X + bb.Max.X) / 2.0
                dy = mm(ty_mm) - (bb.Min.Y + bb.Max.Y) / 2.0
                DB.ElementTransformUtils.MoveElement(doc, tn.Id, DB.XYZ(dx, dy, 0.0))

        for kind, tn_b, x_brk, y_target, x_line_to in auto_brackets:
            bb_y = bb_y_mm(tn_b)
            if bb_y is None:
                continue
            dx_mm = 0.0
            if kind == 'right_align_left':
                bb_full = tn_b.get_BoundingBox(vista)
                if bb_full is not None:
                    dx_mm = (x_brk - 5.0) - (bb_full.Max.X / mm(1.0) - 1.0)
            dy_mm = y_target - (bb_y[0] + bb_y[1]) / 2.0
            DB.ElementTransformUtils.MoveElement(doc, tn_b.Id, DB.XYZ(mm(dx_mm), mm(dy_mm), 0.0))
            b_bot, b_top = bb_y[0] + dy_mm, bb_y[1] + dy_mm
            draw_line(x_brk, b_bot, x_brk, b_top, ls_chamada)
            if kind in ('right', 'right_align_left'):
                draw_line(x_brk - 3.0, b_top, x_brk, b_top, ls_chamada)
                draw_line(x_brk - 3.0, b_bot, x_brk, b_bot, ls_chamada)
                if x_line_to is not None:
                    draw_line(x_brk, y_target, x_line_to, y_target, ls_chamada)
            else:
                draw_line(x_brk, b_top, x_brk + 3.0, b_top, ls_chamada)
                draw_line(x_brk, b_bot, x_brk + 3.0, b_bot, ls_chamada)

        # Colchete '[' do DPS FV com chamada contornando
        bb_p = bb_y_mm(tn_dps)
        if bb_p is not None:
            p_bot, p_top = bb_p[0], bb_p[1]
            p_mid = (p_bot + p_top) / 2.0
            draw_line(x_brk_dps, p_bot, x_brk_dps, p_top, ls_chamada)
            draw_line(x_brk_dps, p_top, x_brk_dps + 3.0, p_top, ls_chamada)
            draw_line(x_brk_dps, p_bot, x_brk_dps + 3.0, p_bot, ls_chamada)
            draw_line(x_brk_dps, p_mid, x_brk_dps - 7.0, p_mid, ls_chamada)
            draw_line(x_brk_dps - 7.0, p_mid, x_brk_dps - 7.0, y_dps_c + 15.0, ls_chamada)
            draw_line(x_brk_dps - 7.0, y_dps_c + 15.0, x_dps_pe - 18.0, y_dps_c + 11.5, ls_chamada)

        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou a geração do diagrama.')
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise

    return vista, criada_agora


class JanelaDiagramaFV(forms.WPFWindow):

    def __init__(self):
        forms.WPFWindow.__init__(self, XAML_FILE)
        phase_ui.aplicar_tema_md3(self)
        self.vista_gerada = None
        self.abrir_ao_fechar = False

        self.BtnImportarJson.Click += self.importar_json_click
        self.BtnLimparCampos.Click += self.limpar_campos_click
        self.BtnAbrirVista.Click += self.abrir_vista_click
        self.BtnGerar.Click += self.gerar_click
        self.BtnCancelar.Click += lambda s, e: self.Close()
        self.CmbTipoSistema.SelectionChanged += lambda s, e: self.atualizar_visibilidade_modo()
        self.CmbHibRedeCA.SelectionChanged += lambda s, e: self.atualizar_cabo_ca_por_rede()

        for tb in (self.TxtPlacas, self.TxtStrings, self.TxtPotWp, self.TxtVmpUnit, self.TxtVocUnit, self.TxtIscUnit):
            tb.TextChanged += lambda s, e: self.atualizar_previa_arranjo()

        self.atualizar_visibilidade_modo()
        self.atualizar_previa_arranjo()

        cached_data, cached_origem = carregar_cache_json_sessao()
        if cached_data is not None:
            self._aplicar_json_data(cached_data, cached_origem or u'sessão anterior')

    def eh_modo_hibrido(self):
        return self.CmbTipoSistema.SelectedIndex == 1

    def atualizar_visibilidade_modo(self):
        hib = self.eh_modo_hibrido()
        self.GrpDriveSolar.Visibility = Visibility.Collapsed if hib else Visibility.Visible
        self.GrpOffGridHibrido.Visibility = Visibility.Visible if hib else Visibility.Collapsed

    def atualizar_previa_arranjo(self):
        n_pl = int(parse_num(self.TxtPlacas.Text, 7) or 7)
        n_st = int(parse_num(self.TxtStrings.Text, 1) or 1)
        wp = parse_num(self.TxtPotWp.Text, 620.0) or 620.0
        vmp = parse_num(self.TxtVmpUnit.Text, 40.74) or 40.74
        voc = parse_num(self.TxtVocUnit.Text, 49.08) or 49.08
        isc = parse_num(self.TxtIscUnit.Text, 16.08) or 16.08
        self.TxtResumoArranjo.Text = (
            u'Prévia: {}S{}P | VMP = {} Vcc | VOC = {} Vcc | ISC = {} A | Potência = {} kWp'
        ).format(n_pl, n_st, fmt_br(n_pl * vmp), fmt_br(n_pl * voc), fmt_br(n_st * isc), fmt_br((n_pl * n_st * wp) / 1000.0))

    def limpar_campos_click(self, sender, e):
        limpar_cache_json_sessao()
        self.CmbTipoSistema.SelectedIndex = 0
        self.TxtNomeVista.Text = u'Diagrama Multifilar FV'
        self.TxtPlacas.Text = u'7'
        self.TxtStrings.Text = u'1'
        self.TxtPotWp.Text = u'620'
        self.TxtCaboCC.Text = u'4'
        self.TxtCaboPe.Text = u'6'
        self.TxtVmpUnit.Text = u'40,74'
        self.TxtVocUnit.Text = u'49,08'
        self.TxtIscUnit.Text = u'16,08'
        self.TxtDisjUe.Text = u'600'
        self.TxtDisjIn.Text = u'25'
        self.TxtDisjIcu.Text = u'6'
        self.TxtDpsUcpv.Text = u'600'
        self.TxtDpsIn.Text = u'20'
        self.TxtDpsImax.Text = u'40'
        self.TxtInvFab.Text = u'WEG'
        self.TxtInvMod.Text = u'CFW500B10P0B2DB20H03SDG2'
        self.TxtInvTensao.Text = u'220'
        self.CmbInvFases.SelectedIndex = 0
        self.CmbHibRedeCA.SelectedIndex = 0
        self.TxtCaboBomba.Text = u'3×4 mm² + PE'
        self.TxtBombaMod.Text = u''
        self.TxtBombaCv.Text = u''
        self.TxtBombaQ.Text = u''
        self.TxtBombaAmt.Text = u''
        self._bat_dod_pct = 80.0
        self.TxtJsonStatus.Text = u'Campos restaurados para o padrão e cache da sessão limpo.'
        self.atualizar_visibilidade_modo()
        self.atualizar_previa_arranjo()

    def abrir_vista_click(self, sender, e):
        nome_vista = to_text(self.TxtNomeVista.Text).strip() or u'Diagrama Multifilar FV'
        alvo = None
        for vd in DB.FilteredElementCollector(doc).OfClass(DB.ViewDrafting):
            try:
                if not vd.IsTemplate and to_text(vd.Name).strip().lower() == nome_vista.lower():
                    alvo = vd
                    break
            except Exception:
                continue
        if alvo is None:
            forms.alert(
                u'A vista "{}" ainda não existe no projeto. Clique em "Gerar Diagrama 1:1" primeiro.'
                .format(nome_vista),
                title=u'Diagrama Multifilar FV',
                kind='info')
            return
        self.vista_gerada = alvo
        self.abrir_ao_fechar = True
        self.Close()

    def importar_json_click(self, sender, e):
        caminho = forms.pick_file(file_ext='json', title=u'Importar JSON do Phase-Solar (memorial-solar-revit-*.json)')
        if not caminho:
            return
        try:
            with codecs.open(caminho, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception as ex:
            forms.alert(u'Não foi possível ler o JSON:\n{}'.format(ex), title=u'Erro ao importar', kind='error')
            return
        nome_arq = os.path.basename(caminho)
        salvar_cache_json_sessao(data, nome_arq)
        self._aplicar_json_data(data, nome_arq)

    def _aplicar_json_data(self, data, origem_nome=u''):

        gs = data.get('geracaoSolar') or {}
        cabos = data.get('cabosEProtecoes') or {}
        cc = cabos.get('circuitoCC') or {}
        cm = cabos.get('circuitoMotor') or {}
        cb = cabos.get('circuitoBaterias') or {}
        ca = cabos.get('circuitoCA') or {}
        inv = data.get('inversor') or {}
        bat = data.get('baterias') or {}
        bomba = data.get('bomba') or {}
        poco = data.get('poco') or {}
        sis = data.get('sistema') or {}

        tipo_sis = to_text(sis.get('tipo') or inv.get('tipo') or u'').lower()
        is_offgrid = (tipo_sis == 'off-grid') or (bool(bat) and tipo_sis != 'drive-solar')
        self.CmbTipoSistema.SelectedIndex = 1 if is_offgrid else 0
        self.atualizar_visibilidade_modo()

        mod_str = to_text(gs.get('modulosPorString') or '').split('/')[0].strip()
        n_pl = int(float(mod_str)) if mod_str else int(gs.get('quantidadeModulos') or 7)
        self.TxtPlacas.Text = to_text(n_pl)
        self.TxtStrings.Text = to_text(int(gs.get('totalStrings') or 1))
        if gs.get('potenciaWp'):
            self.TxtPotWp.Text = fmt_num_clean(gs['potenciaWp'])
        if gs.get('vmpUnitV'):
            self.TxtVmpUnit.Text = fmt_br(gs['vmpUnitV'])
        if gs.get('vocUnitV'):
            self.TxtVocUnit.Text = fmt_br(gs['vocUnitV'])
        if gs.get('iscUnitA'):
            self.TxtIscUnit.Text = fmt_br(gs['iscUnitA'])
        if cc.get('caboSolarMm2'):
            self.TxtCaboCC.Text = fmt_num_clean(cc['caboSolarMm2'])
        if cc.get('aterramentoPeMm2'):
            self.TxtCaboPe.Text = fmt_num_clean(cc['aterramentoPeMm2'])

        disj = cc.get('disjuntor') or {}
        ue_v = disj.get('ueVcc') or cc.get('tensaoIsolamentoVcc')
        in_a = disj.get('inA') or cc.get('disjuntorCCA')
        if ue_v:
            self.TxtDisjUe.Text = fmt_num_clean(ue_v)
        if in_a:
            self.TxtDisjIn.Text = fmt_num_clean(in_a)
        if disj.get('icuKa'):
            self.TxtDisjIcu.Text = fmt_num_clean(disj['icuKa'])

        dps = cc.get('dps') or {}
        ucpv = dps.get('ucpvVcc') or cc.get('dpsCCVcc')
        if ucpv:
            self.TxtDpsUcpv.Text = fmt_num_clean(ucpv)
        if dps.get('inKa'):
            self.TxtDpsIn.Text = fmt_num_clean(dps['inKa'])
        if dps.get('imaxKa'):
            self.TxtDpsImax.Text = fmt_num_clean(dps['imaxKa'])

        if is_offgrid:
            hib_fab = to_text(inv.get('fabricante') or u'').strip()
            hib_mod = to_text(inv.get('modelo') or u'').strip()
            if hib_fab and hib_mod:
                if hib_mod.lower().startswith(hib_fab.lower()):
                    self.TxtHibModelo.Text = hib_mod
                else:
                    self.TxtHibModelo.Text = u'{} {}'.format(hib_fab, hib_mod)
            elif hib_mod:
                self.TxtHibModelo.Text = hib_mod
            else:
                self.TxtHibModelo.Text = u''
            if inv.get('potenciaNominalKw'):
                self.TxtHibPotKw.Text = fmt_num_clean(inv['potenciaNominalKw'])
            if inv.get('topologiaRedeCA'):
                self._selecionar_rede_ca(to_text(inv['topologiaRedeCA']))
            if ca.get('disjuntorCurvaCA'):
                self.TxtHibDisjCA.Text = fmt_num_clean(ca['disjuntorCurvaCA'])
            if ca.get('condutoresMm2'):
                self.TxtHibCaboCA.Text = to_text(ca['condutoresMm2'])
            if bat.get('quantidadeUnidades'):
                self.TxtBatQtd.Text = to_text(int(bat['quantidadeUnidades']))
            if bat.get('tensaoNominalBancoVcc') or bat.get('tensaoBateriaV'):
                self.TxtBatTensao.Text = fmt_num_clean(bat.get('tensaoNominalBancoVcc') or bat.get('tensaoBateriaV'))
            if bat.get('capacidadeUnitariaAh'):
                self.TxtBatAh.Text = fmt_num_clean(bat['capacidadeUnitariaAh'])
            if bat.get('modeloBateria'):
                self.TxtBatModelo.Text = to_text(bat['modeloBateria'])
            if cb.get('caboBateriaMm2'):
                self.TxtBatCaboMm2.Text = fmt_num_clean(cb['caboBateriaMm2'])
            if cb.get('disjuntorMccbA'):
                self.TxtBatMccbA.Text = fmt_num_clean(cb['disjuntorMccbA'])
            try:
                dod_val = float(bat.get('dodPercentual') or 80.0)
                if dod_val <= 1.0:
                    dod_val *= 100.0
                self._bat_dod_pct = dod_val if 0.0 < dod_val <= 100.0 else 80.0
            except Exception:
                self._bat_dod_pct = 80.0
        else:
            self.TxtInvFab.Text = to_text(inv.get('fabricante') or u'')
            self.TxtInvMod.Text = to_text(inv.get('modelo') or u'')
            tensao_inv = inv.get('tensaoSaidaV') or cm.get('tensaoV') or 220
            self.TxtInvTensao.Text = fmt_num_clean(tensao_inv)
            fases = int(cm.get('fases') or inv.get('fasesSaida') or 3)
            self.CmbInvFases.SelectedIndex = 1 if fases == 1 else 0
            if cm.get('caboTexto'):
                self.TxtCaboBomba.Text = to_text(cm['caboTexto']).replace(u' + T', u' + PE')
            self.TxtBombaMod.Text = to_text(bomba.get('modelo') or u'')
            self.TxtBombaCv.Text = fmt_num_clean(bomba['potenciaHP']) if bomba.get('potenciaHP') else u''
            self.TxtBombaQ.Text = fmt_num_clean(poco['vazao_m3h']) if poco.get('vazao_m3h') else u''
            self.TxtBombaAmt.Text = fmt_num_clean(poco['amt_mca']) if poco.get('amt_mca') else u''

        loc = poco.get('aldeia') or to_text(sis.get('localidade') or u'').split(u' - ')[0].strip()
        if loc:
            self.TxtNomeVista.Text = sanitizar_nome_vista(u'Diagrama Multifilar FV - {}'.format(loc))

        modo_lbl = u'Off-Grid / Híbrido' if is_offgrid else u'Drive Solar'
        self.TxtJsonStatus.Text = u'JSON carregado ({}): {}'.format(modo_lbl, origem_nome or u'sessão')
        self.atualizar_previa_arranjo()

    def _selecionar_rede_ca(self, valor):
        txt = to_text(valor).strip()
        txt_u = txt.upper()
        for idx, item in enumerate(self.CmbHibRedeCA.Items):
            if to_text(item.Content).strip().upper() == txt_u:
                self.CmbHibRedeCA.SelectedIndex = idx
                return
        if u'TRIF' in txt_u:
            self.CmbHibRedeCA.SelectedIndex = 4 if u'127' in txt_u else 3
        elif u'BIF' in txt_u:
            self.CmbHibRedeCA.SelectedIndex = 2
        elif u'127' in txt_u:
            self.CmbHibRedeCA.SelectedIndex = 1
        else:
            self.CmbHibRedeCA.SelectedIndex = 0

    def atualizar_cabo_ca_por_rede(self):
        if self.CmbHibRedeCA.SelectedItem is None:
            return
        rede_u = to_text(self.CmbHibRedeCA.SelectedItem.Content).strip().upper()
        if u'TRIF' in rede_u:
            n_fases = 3
        elif u'BIF' in rede_u:
            n_fases = 2
        else:
            n_fases = 1

        fase_lbl = u'Fase' if n_fases == 1 else u'Fases'
        atual = to_text(self.TxtHibCaboCA.Text).strip()
        if not atual:
            self.TxtHibCaboCA.Text = u'{}x {} (6) + 1x Neutro (6) + 1x Terra PE (6) mm²'.format(n_fases, fase_lbl)
            return

        if re.search(r'(?i)^\s*\d+\s*[x×]\s*Fases?', atual):
            self.TxtHibCaboCA.Text = re.sub(
                r'(?i)^\s*\d+\s*[x×]\s*Fases?',
                u'{}x {}'.format(n_fases, fase_lbl),
                atual,
                count=1
            )
        elif re.search(r'^\s*\d+\s*[x×]', atual):
            self.TxtHibCaboCA.Text = re.sub(
                r'^\s*\d+\s*[x×]',
                u'{}×'.format(n_fases + 1),
                atual,
                count=1
            )

    def gerar_click(self, sender, e):
        n_pl = int(parse_num(self.TxtPlacas.Text, 0) or 0)
        n_st = int(parse_num(self.TxtStrings.Text, 1) or 1)
        wp = parse_num(self.TxtPotWp.Text, 0)
        vmp = parse_num(self.TxtVmpUnit.Text, 0)
        voc = parse_num(self.TxtVocUnit.Text, 0)
        isc = parse_num(self.TxtIscUnit.Text, 0)
        if n_pl < 1 or n_st < 1 or not wp or not vmp or not voc or not isc:
            forms.alert(u'Preencha valores numéricos válidos para o arranjo fotovoltaico.', title=u'Aviso', kind='confirm')
            return

        cabo_cc_mm2 = parse_num(self.TxtCaboCC.Text, 4) or 4
        cabo_secao = u'{} mm²'.format(fmt_num_clean(cabo_cc_mm2))

        hib = self.eh_modo_hibrido()
        fases_saida = 1 if self.CmbInvFases.SelectedIndex == 1 else 3
        tensao_inv = fmt_num_clean(parse_num(self.TxtInvTensao.Text, 220) or 220)
        fase_lbl = u'1Ø' if fases_saida == 1 else u'3Ø'
        fab = to_text(self.TxtInvFab.Text).strip()
        mod_inv = to_text(self.TxtInvMod.Text).strip()

        inv_linhas = [
            u'INVERSOR DE FREQUÊNCIA',
            u'Bombeamento Solar • {} V ({})'.format(tensao_inv, fase_lbl),
        ]
        if fab and mod_inv and fab != u'Genérico':
            inv_linhas.append(u'{} {} (ou equivalente)'.format(fab, mod_inv))
        elif mod_inv:
            inv_linhas.append(u'{} (ou equivalente)'.format(mod_inv))

        cabo_bomba = to_text(self.TxtCaboBomba.Text).strip() or u'3×4 mm² + PE'
        b_mod = to_text(self.TxtBombaMod.Text).strip()
        b_cv = to_text(self.TxtBombaCv.Text).strip()
        b_q = to_text(self.TxtBombaQ.Text).strip()
        b_amt = to_text(self.TxtBombaAmt.Text).strip()

        linhas_bomba = [u'BOMBA SUBMERSA' if (b_mod or b_q) else u'VAI PARA A BOMBA']
        if b_mod:
            itens = [u'{} (ou equivalente)'.format(b_mod)]
            if b_cv:
                itens.append(u'{} CV'.format(b_cv))
            itens.append(u'{} V ({})'.format(tensao_inv, fase_lbl))
            linhas_bomba.append(u' • '.join(itens))
        if b_q and b_amt:
            linhas_bomba.append(u'Q = {} m³/h | AMT = {} mca'.format(b_q, b_amt))
        linhas_bomba.append(u'Cabo: {}'.format(cabo_bomba))

        bat_tensao_num = parse_num(self.TxtBatTensao.Text, 48.0) or 48.0
        bat_ah_num = parse_num(self.TxtBatAh.Text, 100.0) or 100.0

        params = {
            'modo': 'off-grid' if hib else 'drive-solar',
            'nome_vista': to_text(self.TxtNomeVista.Text).strip() or u'Diagrama Multifilar FV',
            'n_placas': n_pl,
            'n_strings': n_st,
            'vmp_arranjo': n_pl * vmp,
            'voc_arranjo': n_pl * voc,
            'isc_arranjo': n_st * isc,
            'pot_kwp': (n_pl * n_st * wp) / 1000.0,
            'cabo_secao': cabo_secao,
            'cabo_pe_mm2': fmt_num_clean(parse_num(self.TxtCaboPe.Text, 6) or 6) if to_text(self.TxtCaboPe.Text).strip() else u'',
            'disj_un': u'{} Vcc'.format(fmt_num_clean(parse_num(self.TxtDisjUe.Text, 600) or 600)),
            'disj_in': u'{} A'.format(fmt_num_clean(parse_num(self.TxtDisjIn.Text, 25) or 25)),
            'disj_icu': u'{} kA'.format(fmt_num_clean(parse_num(self.TxtDisjIcu.Text, 6) or 6)),
            'dps_un': u'{} Vcc'.format(fmt_num_clean(parse_num(self.TxtDpsUcpv.Text, 600) or 600)),
            'dps_in': u'{} kA'.format(fmt_num_clean(parse_num(self.TxtDpsIn.Text, 20) or 20)),
            'dps_imax': u'{} kA'.format(fmt_num_clean(parse_num(self.TxtDpsImax.Text, 40) or 40)),
            'fases_saida': fases_saida,
            'inv_desc': u'\n'.join(inv_linhas),
            'bomba_bloco_txt': u'\n'.join(linhas_bomba),
            # Campos Off-Grid / Hibrido
            'hib_modelo': to_text(self.TxtHibModelo.Text).strip(),
            'hib_pot_kw': fmt_num_clean(parse_num(self.TxtHibPotKw.Text, 5.0) or 5.0),
            'hib_rede_ca': (
                to_text(self.CmbHibRedeCA.SelectedItem.Content).strip()
                if self.CmbHibRedeCA.SelectedItem is not None
                else u'Monofásico (F + N - 220V)'
            ),
            'hib_disj_ca': fmt_num_clean(parse_num(self.TxtHibDisjCA.Text, 32) or 32),
            'hib_cabo_ca': to_text(self.TxtHibCaboCA.Text).strip() or u'2×6 mm² + PE',
            'bat_qtd': int(parse_num(self.TxtBatQtd.Text, 2) or 2),
            'bat_tensao_num': bat_tensao_num,
            'bat_tensao': fmt_num_clean(bat_tensao_num),
            'bat_ah_num': bat_ah_num,
            'bat_dod_pct': getattr(self, '_bat_dod_pct', 80.0),
            'bat_modelo': to_text(self.TxtBatModelo.Text).strip(),
            'bat_cabo_mm2': fmt_num_clean(parse_num(self.TxtBatCaboMm2.Text, 35) or 35),
            'bat_mccb_a': fmt_num_clean(parse_num(self.TxtBatMccbA.Text, 150) or 150),
        }

        try:
            vista, criada = gerar_diagrama_fv(params)
            self.vista_gerada = vista
            self.abrir_ao_fechar = (self.ChkAbrirVista.IsChecked == True)
            acao = u'criada' if criada else u'atualizada'
            forms.alert(
                u'Vista de Desenho "{}" {} com sucesso em escala 1:1!'.format(vista.Name, acao),
                title=u'Diagrama Multifilar FV',
                kind='success',
            )
            self.Close()
        except Exception as ex:
            forms.alert(u'Erro ao gerar diagrama:\n{}'.format(ex), title=u'Erro', kind='error')


def main():
    if doc is None or doc.IsFamilyDocument:
        forms.alert(u'Abra um projeto do Revit (não uma família) para usar esta ferramenta.', exitscript=True)
    win = JanelaDiagramaFV()
    win.ShowDialog()
    if win.abrir_ao_fechar and win.vista_gerada is not None:
        try:
            uidoc.ActiveView = win.vista_gerada
        except Exception:
            pass


if __name__ == '__main__':
    main()
