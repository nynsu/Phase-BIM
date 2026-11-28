<p align="center">
  <img src=".github/assets/banner.png" alt="Phase BIM Banner" width="100%">
</p>

# Phase BIM

Extensão para o **Autodesk Revit** desenvolvida para o ecossistema **pyRevit** como parte do ecossistema **Phase**, com foco em automação, cálculo e produtividade para projetos de instalações elétricas prediais e industriais.

## 🚀 Funcionalidades

- **Locação de Eletroduto (`LocEletroduto`):**
  - Classifica automaticamente os eletrodutos (`Sobreposto`, `Enterrado`, `Embutido na Laje` ou `Parede`).
  - Interface visual dedicada com ajuste da altura de laje, prévia em tempo real, quantitativo em metros e filtros por diâmetro e situação.
  - Gravação transacional segura no Revit com suporte completo a Undo (`Ctrl+Z`).
- **Especificação de Bomba (`EspecBomba`):**
  - Lista as bombas do projeto e permite editar especificações técnicas diretamente pela interface.
  - Gera e padroniza automaticamente o parâmetro *"Descrição do Material"* para a bomba e para o Quadro de Comando de Bombas (QCB).
  - Gravação individual ou combinada com validação prévia de dados.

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
