<p align="center">
  <img src=".github/assets/banner.png" alt="Phase BIM Banner" width="100%">
</p>

# Phase BIM

Extensão para o **Autodesk Revit** desenvolvida para o ecossistema **pyRevit** como parte do ecossistema **Phase**, com foco em automação, cálculo e produtividade para projetos de instalações elétricas prediais e industriais.

## 🚀 Funcionalidades

- **Diagrama Multifilar FV (`DiagramaFV`):**
  - Geração automática de **Diagramas Multifilares Fotovoltaicos (1:1)** em `ViewDrafting` com 10 famílias 2D `.rfa` no padrão **IEC 60617**.
  - Suporte completo aos modos **Drive Solar** (Bombeamento sem Baterias) e **Off-Grid / Híbrido** (Banco de Baterias LiFePO4 com capacidade nominal/útil e **QPBB**).
  - Importação direta do `.json` exportado pelo **Phase-Solar** (`phase-solar-revit-v2`), com cache de sessão compartilhado com o `EspecBomba` e atualização automática de **Cabos CA** conforme a topologia da rede.
- **Especificação de Bomba (`EspecBomba`):**
  - Interface organizada em **3 abas** (*Bomba e Dados*, *Quadro e Inversor*, *Cabos e Eletrodos*) com sub-abas independentes para **QCB (Bomba)** e **QPBB (Baterias)** em projetos híbridos.
  - Importação de arquivos `.json` do **Phase-Pump** e do **Phase-Solar** com cache compartilhado por projeto, preenchimento automático de dados e lançamento do cabo de força em eletrodutos conectados.
  - Ajuste e lançamento interativo da família **`Quadro Metálico Sobrepor.rfa`** (`ALTURA × LARGURA × PROFUNDIDADE`, `Descrição do Material` e `Modelo`) para Quadro do Drive e QPBB.
  - Seleção automática de inversores solares **WEG CFW500**, **INVT GD100-PV** (`1Ø` e `3Ø`) e **Deye Híbrido** (`14` modelos `48 Vcc`), além de geração da **Ficha Técnica FV** em `ViewDrafting 1:1` pronta para prancha.
  - Cálculo de cabos dos eletrodos (`NE`, `ND`, `REF`), geração de tabela, **Perfil Esquemático do Poço** (`ViewDrafting 1:1`) e lançamento/remoção automática dos **3 sensores de nível** (`Sensor_Poço.rfa`).
- **Locação de Eletroduto (`LocEletroduto`):**
  - Classifica automaticamente os eletrodutos (`Sobreposto`, `Enterrado`, `Embutido na Laje` ou `Parede`) com ajuste da altura de laje, prévia em tempo real, quantitativo em metros e filtros por diâmetro e situação.
- **Alinhar e Conectar Eletroduto (`AlinharEletroduto`):**
  - Alinha eletrodutos em eixo (`XY`) e elevação (`Z`), unindo trechos paralelos ou inserindo curva/luva automática (`NewElbowFitting`).
- **Lançar Cabo (`LancarCabo`):**
  - Lançamento manual de cabos (tipo de condutor, bitola e quantidade de vias) em eletrodutos selecionados e na rede conectada, com inspeção, limpeza e verificação pela **NBR 5410**.
- **Editor de Famílias (`EditorFamilias`):**
  - Edição em lote de múltiplos tipos e instâncias com filtro por **Tabela/Schedule**, **Categoria**, exportação CSV e remoção de fórmulas travadas no `.rfa`.
- **Experiência Visual Unificada (`lib/phase_ui.py`):**
  - Ribbon organizada em painéis temáticos (*Instalações* com `Eletrodutos.stack`, *Solar & Bombeamento*, *Famílias* e *Beta*) com ícones em duas cores (tema claro/escuro) e diálogos modais padronizados (Informação, Confirmação, Sucesso e Falha).

## 📦 Como Instalar no Autodesk Revit

### Pré-requisitos
- **Autodesk Revit** (versões compatíveis com o pyRevit).
- **[pyRevit](https://github.com/eirannejad/pyRevit)** instalado e configurado.

### Passo a Passo

1. Acesse a página de **[Releases](https://github.com/nynsu/Phase-BIM/releases/latest)** e baixe a versão mais recente:
   - **Instalador (`.exe`):** execute o instalador e siga as instruções na tela.
   - **Pacote compactado (`.zip`):** extraia a pasta `Phase BIM.extension` para `%APPDATA%\pyRevit\Extensions`.
2. Abra ou reinicie o **Autodesk Revit** (ou clique em **pyRevit → Reload**).
3. Uma nova aba chamada **Phase BIM** estará disponível na faixa de opções (Ribbon) do Revit.

## 🌐 Ecossistema Phase

- **Phase BIM:** Extensão para Autodesk Revit (pyRevit) voltada a automação, cálculo e produtividade em projetos elétricos.
- **Phase Solar:** Aplicação web para dimensionamento e projetos fotovoltaicos ([phase-solar.vercel.app](https://phase-solar.vercel.app)).
- **Phase Pump:** Ferramenta dedicada ao dimensionamento e especificação de sistemas de bombeamento.

## 🛠️ Tecnologias Utilizadas

- **Python (IronPython / pyRevit CLI)**
- **Revit API** (Autodesk Revit SDK)
- **XAML / WPF** para construção das interfaces gráficas (UI)

## 📄 Licença

Este projeto está licenciado sob a **GNU General Public License v3.0 (GPLv3)** - consulte o arquivo [LICENSE](LICENSE) para mais detalhes. Qualquer projeto derivado deve manter a atribuição de autoria e permanecer sob código aberto.
