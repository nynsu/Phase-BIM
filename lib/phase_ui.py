# -*- coding: utf-8 -*-
"""Utilitário compartilhado de diálogos visuais (Phase BIM).

Padroniza todas as janelas de alerta/confirmação/sucesso/falha no estilo Phase BIM:
  - info    (Azul):    #184C87
  - confirm (Amarelo): #D97706
  - success (Verde):   #1E7B4A
  - error   (Vermelho):#A93232
"""
import sys

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

import System
from System.Windows import Thickness, Visibility, WindowStartupLocation
from System.Windows.Controls import Button, TextBox
from System.Windows.Input import Key
from System.Windows.Markup import XamlReader
from System.Windows.Media import Brushes, Color, SolidColorBrush

from pyrevit import forms

try:
    _TXT_TYPES = (unicode, str)
except NameError:
    _TXT_TYPES = (str,)

_ORIG_ALERT = getattr(forms, '_phase_orig_alert', forms.alert)

THEMES = {
    'info': '#184C87',
    'confirm': '#D97706',
    'success': '#1E7B4A',
    'error': '#A93232',
}

DEFAULT_TITLES = {
    'info': u'Informação',
    'confirm': u'Confirmação',
    'success': u'Sucesso',
    'error': u'Falha',
}

DIALOG_XAML = u'''
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        WindowStyle="None"
        AllowsTransparency="True"
        Background="Transparent"
        ResizeMode="NoResize"
        ShowInTaskbar="False"
        Topmost="True"
        WindowStartupLocation="CenterScreen"
        SizeToContent="Height"
        Width="460"
        MinHeight="165"
        MaxHeight="560"
        FontFamily="Segoe UI"
        FontSize="12.5"
        Foreground="#1E2530">
    <Window.Resources>
        <Style x:Key="BtnSec" TargetType="Button">
            <Setter Property="Background" Value="#F3F5F8"/>
            <Setter Property="Foreground" Value="#1E2530"/>
            <Setter Property="BorderBrush" Value="#B9C3D0"/>
            <Setter Property="BorderThickness" Value="1"/>
            <Setter Property="Padding" Value="14,6"/>
            <Setter Property="MinWidth" Value="80"/>
            <Setter Property="FontWeight" Value="SemiBold"/>
            <Setter Property="Cursor" Value="Hand"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="Button">
                        <Border x:Name="Bd" Background="{TemplateBinding Background}"
                                BorderBrush="{TemplateBinding BorderBrush}"
                                BorderThickness="{TemplateBinding BorderThickness}"
                                CornerRadius="4" Padding="{TemplateBinding Padding}">
                            <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter TargetName="Bd" Property="Background" Value="#E5EAF1"/>
                                <Setter TargetName="Bd" Property="BorderBrush" Value="#1F5FA8"/>
                            </Trigger>
                            <Trigger Property="IsPressed" Value="True">
                                <Setter TargetName="Bd" Property="Background" Value="#D6E0EC"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>
        <Style x:Key="BtnPri" TargetType="Button" BasedOn="{StaticResource BtnSec}">
            <Setter Property="Background" Value="#1F5FA8"/>
            <Setter Property="Foreground" Value="White"/>
            <Setter Property="BorderBrush" Value="#1F5FA8"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="Button">
                        <Border x:Name="Bd" Background="{TemplateBinding Background}"
                                BorderBrush="{TemplateBinding BorderBrush}"
                                BorderThickness="{TemplateBinding BorderThickness}"
                                CornerRadius="4" Padding="{TemplateBinding Padding}">
                            <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter TargetName="Bd" Property="Background" Value="#184E8C"/>
                            </Trigger>
                            <Trigger Property="IsPressed" Value="True">
                                <Setter TargetName="Bd" Property="Background" Value="#133E70"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>
    </Window.Resources>
    <Grid x:Name="RootBackdrop" Background="Transparent">
        <Border x:Name="CardBorder" Margin="10" Width="460" MinHeight="165" MaxHeight="560"
                HorizontalAlignment="Center" VerticalAlignment="Center"
                Background="White" BorderBrush="#BFC8D4" BorderThickness="1" CornerRadius="8">
            <Border.Effect>
                <DropShadowEffect BlurRadius="16" ShadowDepth="3" Opacity="0.28" Color="#101824"/>
            </Border.Effect>
            <Grid>
                <Grid.RowDefinitions>
                    <RowDefinition Height="Auto"/>
                    <RowDefinition Height="*"/>
                    <RowDefinition Height="Auto"/>
                </Grid.RowDefinitions>

                <Border x:Name="BrdHeader" Grid.Row="0" Background="#184C87" CornerRadius="7,7,0,0" Padding="16,11">
                    <TextBlock x:Name="TxtTitle" Text="Informação" Foreground="White" FontSize="14" FontWeight="Bold"
                               TextTrimming="CharacterEllipsis"/>
                </Border>

                <ScrollViewer Grid.Row="1" MaxHeight="360" VerticalScrollBarVisibility="Auto"
                              HorizontalScrollBarVisibility="Disabled" Padding="16,14,16,10">
                    <StackPanel>
                        <TextBox x:Name="TxtMsg" IsReadOnly="True" BorderThickness="0" Background="Transparent"
                                 TextWrapping="Wrap" Foreground="#243040" FontSize="12.5" Padding="0"/>
                        <TextBlock x:Name="TxtSubMsg" Visibility="Collapsed" TextWrapping="Wrap"
                                   Foreground="#526071" FontSize="11.5" Margin="0,8,0,0"/>
                    </StackPanel>
                </ScrollViewer>

                <StackPanel x:Name="PnlButtons" Grid.Row="2" Orientation="Horizontal"
                            HorizontalAlignment="Right" Margin="16,6,16,14"/>
            </Grid>
        </Border>
    </Grid>
</Window>
'''


def _to_text(val):
    if val is None:
        return u''
    if isinstance(val, _TXT_TYPES):
        try:
            return unicode(val)
        except NameError:
            return str(val)
    try:
        return unicode(val)
    except NameError:
        return str(val)


def _brush(hex_str):
    h = hex_str.lstrip('#')
    r = int(h[0:2], 16)
    g = int(h[2:4], 16)
    b = int(h[4:6], 16)
    br = SolidColorBrush(Color.FromRgb(r, g, b))
    br.Freeze()
    return br


def _inferir_tipo(msg, title, ok=True, cancel=False, yes=False, no=False, exitscript=False):
    m = _to_text(msg).lower()
    t = _to_text(title).lower()

    # 1) Falha / Erro explícito
    err_title_kw = (u'erro', u'falha', u'bloquead', u'inválid', u'invalid', u'sem conectividade')
    err_msg_kw = (
        u'erro ao ', u'não foi possível', u'nao foi possivel',
        u'não foi encontrado', u'nao foi encontrado',
        u'falha interna', u'acesso negado',
    )
    if any(k in t for k in err_title_kw) or any(k in m for k in err_msg_kw):
        return 'error'
    if exitscript and any(k in m for k in (u'abra um projeto', u'nenhum', u'não encontrad', u'nao encontrad')):
        return 'error'

    # 2) Confirmação / Aviso (botões de escolha ou alertas de atenção)
    if yes or no or cancel:
        return 'confirm'
    warn_title_kw = (u'aviso', u'atenção', u'atencao', u'confirm', u'insuficiente', u'dados não gravados')
    if any(k in t for k in warn_title_kw):
        return 'confirm'

    # 3) Sucesso explícito
    ok_kw = (
        u'sucesso', u'concluído', u'concluido', u'atualizado', u'atualizada',
        u'atualizados', u'atualizadas', u'gravado', u'gravada', u'gravados',
        u'criada', u'criado', u'exportado', u'removida', u'alinhado', u'conectado',
        u'pronto',
    )
    if any(k in t for k in ok_kw) or any(k in m for k in ok_kw):
        return 'success'

    # 4) Informação padrão
    return 'info'


def _apply_parent_backdrop(win, backdrop):
    try:
        app = System.Windows.Application.Current
        if app is None:
            return
        for w in app.Windows:
            if w is not win and getattr(w, 'IsVisible', False) and getattr(w, 'IsActive', False):
                w_w = w.ActualWidth if w.ActualWidth > 0 else w.Width
                w_h = w.ActualHeight if w.ActualHeight > 0 else w.Height
                if w_w > 100 and w_h > 100:
                    win.WindowStartupLocation = WindowStartupLocation.Manual
                    win.SizeToContent = System.Windows.SizeToContent.Manual
                    win.MaxHeight = w_h
                    win.Left = w.Left
                    win.Top = w.Top
                    win.Width = w_w
                    win.Height = w_h
                    backdrop.Background = SolidColorBrush(Color.FromArgb(0x66, 0x00, 0x00, 0x00))
                    return
    except Exception:
        pass


def alert(msg, title=None, sub_msg=None, expanded=None, footer='',
          ok=True, cancel=False, yes=False, no=False, retry=False,
          warn_icon=True, options=None, exitscript=False, kind=None):
    """Exibe diálogo modal padronizado Phase BIM compatível com pyrevit.forms.alert."""
    if options:
        res = _ORIG_ALERT(
            msg, title=title or u'Phase BIM', sub_msg=sub_msg,
            expanded=expanded, footer=footer, ok=ok, cancel=cancel,
            yes=yes, no=no, retry=retry, warn_icon=warn_icon,
            options=options, exitscript=False,
        )
        if exitscript:
            sys.exit()
        return res

    msg_txt = _to_text(msg)
    sub_txt = _to_text(sub_msg)
    if expanded:
        extra = _to_text(expanded)
        sub_txt = u'{}\n\n{}'.format(sub_txt, extra).strip() if sub_txt else extra

    tipo = kind if kind in THEMES else _inferir_tipo(
        msg_txt, title, ok=ok, cancel=cancel, yes=yes, no=no, exitscript=exitscript
    )
    titulo_txt = _to_text(title).strip() or DEFAULT_TITLES.get(tipo, u'Informação')

    win = XamlReader.Parse(DIALOG_XAML)
    backdrop = win.FindName('RootBackdrop')
    brd_hdr = win.FindName('BrdHeader')
    txt_title = win.FindName('TxtTitle')
    txt_msg = win.FindName('TxtMsg')
    txt_sub = win.FindName('TxtSubMsg')
    pnl_btns = win.FindName('PnlButtons')

    brd_hdr.Background = _brush(THEMES[tipo])
    txt_title.Text = titulo_txt
    txt_msg.Text = msg_txt
    if sub_txt:
        txt_sub.Text = sub_txt
        txt_sub.Visibility = Visibility.Visible

    brd_hdr.MouseLeftButtonDown += lambda s, e: win.DragMove()

    resultado = [None]
    esc_val = None
    enter_val = True

    style_pri = win.FindResource('BtnPri')
    style_sec = win.FindResource('BtnSec')

    def _add_btn(label, val, primary=False, margin_right=0):
        btn = Button()
        btn.Content = label
        btn.Style = style_pri if primary else style_sec
        btn.Margin = Thickness(0, 0, margin_right, 0)
        def _on_click(sender, args):
            resultado[0] = val
            win.Close()
        btn.Click += _on_click
        pnl_btns.Children.Add(btn)
        return btn

    if yes or no:
        if cancel:
            _add_btn(u'Cancelar', None, primary=False, margin_right=8)
            esc_val = None
        else:
            esc_val = False if no else None
        if no:
            _add_btn(u'Não', False, primary=False, margin_right=8 if yes else 0)
        if yes:
            _add_btn(u'Sim', True, primary=True, margin_right=0)
            enter_val = True
    elif retry:
        if cancel:
            _add_btn(u'Cancelar', False, primary=False, margin_right=8)
        _add_btn(u'Tentar novamente', True, primary=True, margin_right=0)
        esc_val = False
        enter_val = True
    else:
        if cancel:
            _add_btn(u'Cancelar', None if ok else False, primary=False, margin_right=8 if ok else 0)
            esc_val = None if ok else False
        else:
            esc_val = True
        if ok or not cancel:
            _add_btn(u'OK', True, primary=True, margin_right=0)
            enter_val = True

    def _on_key(sender, args):
        if args.Key == Key.Escape:
            resultado[0] = esc_val
            win.Close()
        elif args.Key == Key.Enter:
            resultado[0] = enter_val
            win.Close()

    _apply_parent_backdrop(win, backdrop)
    win.PreviewKeyDown += _on_key
    win.ShowDialog()

    if exitscript:
        sys.exit()
    return resultado[0]


def instalar_alertas():
    """Substitui pyrevit.forms.alert pelo diálogo padronizado Phase BIM na extensão atual."""
    if not hasattr(forms, '_phase_orig_alert'):
        forms._phase_orig_alert = _ORIG_ALERT
    forms.alert = alert
