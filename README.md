# Leitor Offline

Leitor de texto em voz alta que roda **100% no seu computador**. Ele lê textos colados, arquivos (PDF, inclusive
escaneado, DOCX, TXT, MD, HTML e imagens) e, pela extensão do navegador, **qualquer site**. Depois da instalação,
não precisa de internet.

![Tela de leitura](shots/reading-light.png)

<p>
  <img src="shots/pdf.png" width="49%" alt="Leitura de PDF">
  <img src="shots/reading-theme2.png" width="49%" alt="Tema alternativo">
</p>

## Recursos

- **Destaque sincronizado** da frase e da palavra que está sendo lida, com rolagem automática.
- **Vozes naturais** (Kokoro: Dora, Alex, Santa, e também vozes em inglês, espanhol, francês e italiano) e
  **vozes rápidas** (Piper: Cadu, Faber).
- **Velocidade** de 0,5× a 2×, troca de voz durante a leitura e tempo restante.
- **PDFs mais limpos:** remove cabeçalhos, rodapés e números de página, junta palavras hifenizadas e parágrafos
  quebrados entre páginas.
- **OCR** para PDFs escaneados e imagens: no Windows usa o OCR do próprio sistema; no Linux/Mac, o Tesseract.
- **Continuar lendo:** a biblioteca lembra onde você parou em cada documento.
- **Exportar MP3** do documento inteiro, em segundo plano.
- **Extensão para Chrome/Edge/Brave** que lê páginas da web com as mesmas vozes, destacando o texto na própria página.

## Instalação

Requisito: **Python 3.10 ou mais novo** (no Windows, marque *Add Python to PATH* ao instalar).

```bash
git clone https://github.com/shiftpkphzx09/Leitor_Off_Ext.git
cd Leitor_Off_Ext
```

Depois:

- **Windows:** dê dois cliques em `iniciar.bat`
- **Linux/Mac:** `./iniciar.sh`

Na primeira execução, o script cria o ambiente virtual, instala as dependências e baixa os modelos de voz
(cerca de 250 MB). É a única vez que ele precisa de internet. Em seguida, o app abre em `http://127.0.0.1:5005`.

> Os modelos de voz não ficam no repositório. Eles são baixados por `baixar_modelos.py`, que o `iniciar` roda
> automaticamente quando faltam.

## Extensão do navegador

1. Rode o `iniciar.bat` (ou `iniciar.sh`) pelo menos uma vez.
2. Rode `instalar-extensao.bat` (ou `./instalar-extensao.sh`). Isso permite que a extensão abra o programa sozinha,
   em segundo plano, quando precisar.
3. Abra `chrome://extensions` (no Edge: `edge://extensions`) e ligue o **Modo do desenvolvedor**.
4. Clique em **Carregar sem compactação** e escolha a pasta `extensao/`.

Para usar, aperte **Alt+Shift+L** em qualquer site (ou clique no ícone). Com um texto selecionado, ele lê só a
seleção. **Alt + clique** pula a leitura para um trecho.

## Atalhos do app

| Tecla | Ação |
| --- | --- |
| Espaço | Pausar / continuar |
| ← / → | Frase anterior / próxima |

## Estrutura do projeto

```
app.py              Servidor local (Flask) e API
static/             Interface web
engine.py           Motor de voz Kokoro (natural)
piper_engine.py     Motor de voz Piper (rápido)
engines.py          Junta os dois motores numa interface única
documents.py        Leitura de PDF, DOCX, TXT, MD, HTML e imagens
ocr.py              OCR (Windows.Media.Ocr ou Tesseract)
textproc.py         Limpeza e divisão do texto em frases
speechprep.py       Preparação do texto para a fala
library.py          Biblioteca e progresso de leitura
export.py           Exportação para MP3
baixar_modelos.py   Download dos modelos de voz
extensao/           Extensão do navegador (Manifest V3)
nativo/             Host nativo que permite à extensão iniciar o app
tests/              Testes unitários, de API e ponta a ponta
```

Os dados do usuário (biblioteca e exportações) ficam em `dados/`, que não é versionado. A variável de ambiente
`LEITOR_DADOS` troca essa pasta.

## Testes

```bash
python -m pytest tests --ignore=tests/e2e   # unitários e de API
python -m pytest tests/e2e                  # ponta a ponta (app + extensão num Chromium real)
```

Os testes ponta a ponta precisam de `pip install pytest playwright` e `python -m playwright install chromium`.

## Limitações

- O OCR pode errar em digitalizações de baixa qualidade, tortas ou manuscritas.
- A voz natural (Kokoro) usa mais processador. Em PCs mais fracos, prefira as vozes rápidas, principalmente para
  gerar MP3.
- A extensão não lê páginas internas do navegador (`chrome://…`) nem o visualizador de PDF do navegador. Para PDFs,
  abra o arquivo no próprio app.

## Mais detalhes

O guia de uso completo, em linguagem mais simples, está em [LEIA-ME.md](LEIA-ME.md).

## Créditos

- Vozes [Kokoro](https://github.com/thewh1teagle/kokoro-onnx) (Apache-2.0)
- Vozes Piper cadu/faber via [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (CC0)

## Licença

O código deste projeto está sob a licença [MIT](LICENSE). Os modelos de voz têm licenças próprias (veja Créditos).
