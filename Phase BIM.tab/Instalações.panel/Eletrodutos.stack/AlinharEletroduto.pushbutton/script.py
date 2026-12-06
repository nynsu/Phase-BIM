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
"""Alinhar e Conectar Eletroduto - alinha um eletroduto no eixo (XY) e
elevação (Z) de um eletroduto de referência e conecta os dois trechos."""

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
from Autodesk.Revit.Exceptions import OperationCanceledException
from Autodesk.Revit.UI.Selection import ISelectionFilter, ObjectType

doc = revit.doc
uidoc = revit.uidoc

NOME_FERRAMENTA = u'Alinhar e Conectar Eletroduto'


class FiltroEletroduto(ISelectionFilter):
    def __init__(self, excluir_id=None):
        self.excluir_id = excluir_id

    def AllowElement(self, elem):
        if not isinstance(elem, DB.Electrical.Conduit):
            return False
        if self.excluir_id is not None and elem.Id == self.excluir_id:
            return False
        return True

    def AllowReference(self, reference, position):
        return False


def _conectores_eletroduto(conduit):
    cm = getattr(conduit, 'ConnectorManager', None)
    if cm is None:
        return []
    return list(cm.Connectors)


def _par_conectores_proximos(c1, c2):
    """Retorna (conn1, conn2, dist) entre as pontas mais próximas de c1 e c2."""
    melhor = None
    for a in _conectores_eletroduto(c1):
        for b in _conectores_eletroduto(c2):
            d = a.Origin.DistanceTo(b.Origin)
            if melhor is None or d < melhor[2]:
                melhor = (a, b, d)
    return melhor


def _outro_conector(conduit, conn):
    for c in _conectores_eletroduto(conduit):
        if c.Id != conn.Id:
            return c
    return None


def _conector_externo_ligado(conn):
    """Se conn estiver conectado a outro elemento (ex.: joelho), retorna esse conector externo."""
    if conn is None or not conn.IsConnected:
        return None
    for ref in conn.AllRefs:
        if ref.Owner is not None and ref.Owner.Id != conn.Owner.Id:
            if ref.ConnectorType != DB.ConnectorType.Logical:
                return ref
    return None


def _mesmo_tipo_e_diametro(c1, c2):
    if c1.GetTypeId() != c2.GetTypeId():
        return False
    p1 = c1.get_Parameter(DB.BuiltInParameter.RBS_CONDUIT_DIAMETER_PARAM)
    p2 = c2.get_Parameter(DB.BuiltInParameter.RBS_CONDUIT_DIAMETER_PARAM)
    if p1 is not None and p2 is not None:
        return abs(p1.AsDouble() - p2.AsDouble()) < 1e-4
    return True


def _escolher_ponta_livre_e_oposta(conduit, ponto_ref):
    """Retorna (conn_livre, conn_oposto) priorizando uma ponta desconectada mais próxima de ponto_ref."""
    conns = _conectores_eletroduto(conduit)
    if len(conns) < 2:
        return None, None
    livres = [c for c in conns if not c.IsConnected]
    if len(livres) == 1:
        near = livres[0]
        return near, _outro_conector(conduit, near)
    conns_ord = sorted(conns, key=lambda c: c.Origin.DistanceTo(ponto_ref))
    return conns_ord[0], conns_ord[1]


def _intersecao_ou_aproximacao(p1a, dir1, p2a, dir2):
    """Retorna (p_int_1, p_int_2, delta_move) para conectar duas retas não paralelas."""
    horiz1 = abs(dir1.Z) < 0.01
    horiz2 = abs(dir2.Z) < 0.01
    denom_xy = dir1.X * dir2.Y - dir1.Y * dir2.X
    if horiz1 and horiz2 and abs(denom_xy) > 1e-6:
        wx = p2a.X - p1a.X
        wy = p2a.Y - p1a.Y
        t = (wx * dir2.Y - wy * dir2.X) / denom_xy
        s = (wx * dir1.Y - wy * dir1.X) / denom_xy
        p_int_1 = p1a + dir1.Multiply(t)
        p_int_2 = p2a + dir2.Multiply(s)
        delta = DB.XYZ(0.0, 0.0, p_int_1.Z - p_int_2.Z)
        return p_int_1, p_int_2, delta

    w0 = p1a - p2a
    b = dir1.DotProduct(dir2)
    d = dir1.DotProduct(w0)
    e = dir2.DotProduct(w0)
    denom3 = 1.0 - b * b
    if abs(denom3) <= 1e-6:
        return None, None, None
    t3 = (b * e - d) / denom3
    s3 = (e - b * d) / denom3
    p_int_1 = p1a + dir1.Multiply(t3)
    p_int_2 = p2a + dir2.Multiply(s3)
    return p_int_1, p_int_2, p_int_1 - p_int_2


def alinhar_e_conectar(c_ref, c_alvo):
    loc1 = getattr(c_ref, 'Location', None)
    loc2 = getattr(c_alvo, 'Location', None)
    if not isinstance(loc1, DB.LocationCurve) or not isinstance(loc2, DB.LocationCurve):
        raise Exception(u'Os elementos selecionados precisam ser eletrodutos retos.')

    line1 = loc1.Curve
    line2 = loc2.Curve
    p1a = line1.GetEndPoint(0)
    p1b = line1.GetEndPoint(1)
    dir1 = (p1b - p1a).Normalize()

    p2a = line2.GetEndPoint(0)
    p2b = line2.GetEndPoint(1)
    dir2 = (p2b - p2a).Normalize()

    paralelos = abs(dir1.DotProduct(dir2)) >= 0.98

    t = DB.Transaction(doc, NOME_FERRAMENTA)
    t.Start()
    try:
        if paralelos:
            # Vetor perpendicular do ponto médio do eletroduto alvo até a linha infinita de referência (XY + Z)
            mid2 = (p2a + p2b) * 0.5
            proj = p1a + dir1.Multiply((mid2 - p1a).DotProduct(dir1))
            delta = proj - mid2

            if delta.GetLength() > 1e-5:
                DB.ElementTransformUtils.MoveElement(doc, c_alvo.Id, delta)
                doc.Regenerate()

            par = _par_conectores_proximos(c_ref, c_alvo)
            if par is None:
                raise Exception(u'Não foi possível localizar os conectores dos eletrodutos.')
            conn1_near, conn2_near, _ = par

            if conn1_near.IsConnected:
                raise Exception(u'A ponta do eletroduto de referência já está conectada.')

            conn1_far = _outro_conector(c_ref, conn1_near)
            conn2_far = _outro_conector(c_alvo, conn2_near)

            if _mesmo_tipo_e_diametro(c_ref, c_alvo) and not conn2_near.IsConnected:
                ext_far = _conector_externo_ligado(conn2_far)
                p_fim = ext_far.Origin if ext_far is not None else conn2_far.Origin
                if ext_far is not None:
                    conn2_far.DisconnectFrom(ext_far)
                doc.Delete(c_alvo.Id)
                doc.Regenerate()
                loc1.Curve = DB.Line.CreateBound(conn1_far.Origin, p_fim)
                doc.Regenerate()
                if ext_far is not None:
                    novo_near = _outro_conector(c_ref, conn1_far)
                    if novo_near is not None:
                        novo_near.ConnectTo(ext_far)
                modo = u'unido em um único trecho contínuo'
            else:
                if conn2_near.IsConnected:
                    raise Exception(u'A ponta próxima do segundo eletroduto já está conectada.')
                ponto_encontro = (conn1_near.Origin + conn2_near.Origin) * 0.5
                loc1.Curve = DB.Line.CreateBound(conn1_far.Origin, ponto_encontro)
                loc2.Curve = DB.Line.CreateBound(ponto_encontro, conn2_far.Origin)
                doc.Regenerate()
                par_novo = _par_conectores_proximos(c_ref, c_alvo)
                doc.Create.NewUnionFitting(par_novo[0], par_novo[1])
                modo = u'conectado com luva/união'
        else:
            p_int_1, _, delta = _intersecao_ou_aproximacao(p1a, dir1, p2a, dir2)
            if p_int_1 is None:
                raise Exception(u'Não foi possível calcular a interseção entre os eletrodutos.')

            if delta.GetLength() > 1e-5:
                DB.ElementTransformUtils.MoveElement(doc, c_alvo.Id, delta)
                doc.Regenerate()

            conn1_near, conn1_far = _escolher_ponta_livre_e_oposta(c_ref, p_int_1)
            conn2_near, conn2_far = _escolher_ponta_livre_e_oposta(c_alvo, p_int_1)
            if conn1_near is None or conn2_near is None:
                raise Exception(u'Não foi possível localizar os conectores dos eletrodutos.')
            if conn1_near.IsConnected:
                raise Exception(u'A ponta do eletroduto de referência já está conectada.')
            if conn2_near.IsConnected:
                raise Exception(u'A ponta do segundo eletroduto já está conectada.')

            loc1.Curve = DB.Line.CreateBound(conn1_far.Origin, p_int_1)
            loc2.Curve = DB.Line.CreateBound(conn2_far.Origin, p_int_1)
            doc.Regenerate()

            par_novo = _par_conectores_proximos(c_ref, c_alvo)
            doc.Create.NewElbowFitting(par_novo[0], par_novo[1])
            modo = u'estendido e conectado com curva'

        if t.Commit() != DB.TransactionStatus.Committed:
            raise Exception(u'O Revit não confirmou a operação.')
        return modo
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise


def main():
    try:
        ref1 = uidoc.Selection.PickObject(
            ObjectType.Element,
            FiltroEletroduto(),
            u'1/2: Selecione o eletroduto de REFERÊNCIA (fixo)')
    except OperationCanceledException:
        return

    c_ref = doc.GetElement(ref1.ElementId)
    try:
        ref2 = uidoc.Selection.PickObject(
            ObjectType.Element,
            FiltroEletroduto(excluir_id=c_ref.Id),
            u'2/2: Selecione o eletroduto para ALINHAR e CONECTAR')
    except OperationCanceledException:
        return

    c_alvo = doc.GetElement(ref2.ElementId)
    try:
        alinhar_e_conectar(c_ref, c_alvo)
    except Exception as ex:
        forms.alert(u'Não foi possível alinhar e conectar:\n{}'.format(ex), title=NOME_FERRAMENTA)


if __name__ == '__main__':
    main()
