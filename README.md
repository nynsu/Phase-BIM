<p align="center">
  <img src=".github/assets/banner.png" alt="Phase BIM Banner" width="100%">
</p>

# Phase BIM

Extensão para o **Autodesk Revit** desenvolvida para o ecossistema **pyRevit** como parte do ecossistema **Phase**, com foco em automação, cálculo e produtividade para projetos de instalações elétricas prediais e industriais.

## 🚀 Funcionalidades

- **Especificação de Bomba (`EspecBomba`):**
  - Interface organizada em **3 abas** (*Bomba e Dados*, *Quadro e Inversor*, *Cabos e Eletrodos*) com botões de zoom, checklist de status por bomba e conferência com o circuito elétrico do Revit.
  - Importação de arquivos `.json` do **Phase-Pump** com persistência em cache de sessão, preenchimento automático de dados (incluindo `Corrente_Datasheet`) e lançamento do cabo de força em eletrodutos conectados.
  - Seleção automática do quadro EBARA (`BMS`, `STS`, `APS`) ou modo **Quadro Metálico (Inversor Solar)** com leitura dinâmica de `ALTURA × LARGURA × PROFUNDIDADE` em mm.
  - Seleção automática do **Inversor de Frequência Solar WEG CFW500 IP20** (`220 V` / `380 V`) pela corrente nominal da bomba (`× 1,20` com regra de tolerância e desempate por carcaça) e gravação de `Descrição do Material` e `Modelo` (`REF.: WEG CFW500`).
  - Cálculo de cabos dos eletrodos (`NE`, `ND`, `REF`), geração de tabela no Revit e lançamento/remoção automática dos **3 sensores de nível** (`Sensor_Poço.rfa`) ao lado do poço quando em Relé de Nível (`≤ 200 m`).
- **Locação de Eletroduto (`LocEletroduto`):**
  - Classifica automaticamente os eletrodutos (`Sobreposto`, `Enterrado`, `Embutido na Laje` ou `Parede`).
  - Interface visual dedicada com ajuste da altura de laje, prévia em tempo real, quantitativo em metros e filtros por diâmetro e situação.
  - Gravação transacional segura no Revit com suporte completo a Undo (`Ctrl+Z`).
- **Alinhar e Conectar Eletroduto (`AlinharEletroduto`):**
  - Seleciona um eletroduto de referência e alinha o segundo em eixo (`XY`) e elevação (`Z`).
  - Une trechos paralelos em um único eletroduto contínuo (ou insere luva quando tipo/diâmetro diferem) e estende + cria curva automática (`NewElbowFitting`) em trechos em ângulo.
- **Lançar Cabo (`LancarCabo`):**
  - Lançamento manual de cabos (tipo de condutor, bitola `*mm²_Fase A` e quantidade de vias) em eletrodutos selecionados e em toda a rede conectada.
  - Inspeção e limpeza de cabos já existentes na sequência e verificação automática de taxa de ocupação pela **NBR 5410** com sugestão de diâmetro mínimo.
- **Editor de Famílias (`EditorFamilias`):**
  - Lista todas as famílias lançadas no projeto com filtro por **Tabela/Schedule** (inclusive opção *Só em prancha*), **Categoria**, pesquisa por nome/parâmetro e edição em lote de múltiplos tipos e instâncias.
  - Limpeza rápida de valores, exportação para CSV, seleção/zoom no Revit e remoção automática de fórmulas travadas diretamente no `.rfa` (`EditFamily`).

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
