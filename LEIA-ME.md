# Leitor Offline

Lê em voz alta qualquer texto colado ou arquivo (PDF — inclusive escaneado —, DOCX, TXT, MD, HTML e imagens),
e também **qualquer site** pela extensão do navegador. Interface inspirada no Speechify.
Roda **100% no seu computador**: depois da instalação não usa internet.

## Como usar

1. Instale o **Python 3.10 ou mais novo** (python.org; no Windows marque *Add Python to PATH*).
2. Dê dois cliques em **`iniciar.bat`** (Windows) ou rode **`./iniciar.sh`** (Mac/Linux).
   - Na **primeira vez** ele instala as bibliotecas e baixa as vozes (~250 MB). É a única vez que precisa de internet.
   - Depois, abre o navegador em `http://127.0.0.1:5005` e funciona sem conexão.
3. Cole um texto ou arraste um PDF. Clique em ▶. Clique em qualquer frase para começar dali.

## Recursos

- Destaque da frase e da palavra que está sendo lida; a tela acompanha a leitura.
- Velocidade de 0,5× a 2×, troca de voz a qualquer momento, barra de progresso com tempo restante.
- PDFs: remove cabeçalho/rodapé repetidos e números de página, junta palavras hifenizadas e parágrafos que continuam na página seguinte.
- Vozes: **naturais** (Dora, Alex, Santa – Kokoro; também inglês, espanhol, francês, italiano) e **rápidas** (Cadu, Faber – Piper).
  Se a voz natural ficar mais lenta que a fala no seu computador, o app sugere trocar para uma rápida.
- Atalhos: **Espaço** pausa/continua, **←/→** frase anterior/próxima.
- **Continuar lendo:** a tela inicial lista os documentos recentes com a porcentagem lida; ao abrir, a leitura continua
  de onde você parou (também vale ao abrir de novo o mesmo arquivo). Os documentos ficam na pasta `dados/biblioteca`
  (só no seu computador); o × remove da lista.
- **PDF escaneado e imagens (OCR):** páginas sem texto selecionável são reconhecidas automaticamente. No Windows 10/11
  usa o OCR do próprio Windows (precisa do idioma português instalado, o que é o padrão no Windows em português);
  no Linux/Mac, instale o Tesseract com o idioma `por`.
- **Baixar MP3:** o botão **⤓ MP3** gera um arquivo com a leitura do documento inteiro, na voz e velocidade escolhidas.
  Roda em segundo plano (dá para continuar usando o app ou até fechar a aba) e mostra o progresso. Dica: as vozes
  rápidas (Cadu/Faber) geram o MP3 muito mais depressa que as naturais.

## Extensão do navegador (ler páginas da web)

A pasta **`extensao/`** é uma extensão para Chrome/Edge/Brave que lê qualquer site em voz alta com as mesmas vozes,
destacando a frase e a palavra **na própria página**. O áudio continua sendo gerado no seu computador.

**Instalar (uma vez):**
1. Rode o `iniciar.bat` pelo menos uma vez (ele prepara o programa e baixa as vozes).
2. Dê dois cliques em **`instalar-extensao.bat`** — isso deixa a extensão **abrir o programa sozinha** quando
   precisar (ele fica em segundo plano, sem janela, e fecha sozinho após 30 min sem uso).
   No Linux/Mac: `./instalar-extensao.sh`. Para desfazer: `instalar-extensao.bat --remover`.
3. Abra `chrome://extensions` (no Edge: `edge://extensions`) e ligue o **Modo do desenvolvedor**.
4. Clique em **Carregar sem compactação** e escolha a pasta `extensao`.
5. (Opcional) Fixe o ícone na barra do navegador.

**Usar:** em qualquer site:
- clique no ícone da extensão ou aperte **Alt+Shift+L** → lê o artigo a partir do trecho visível na tela;
- com um texto **selecionado**, o mesmo atalho lê só a seleção;
- botão direito → *Ler seleção em voz alta* / *Ler esta página em voz alta* / *desde o início*;
- **Alt + clique** num trecho → pula a leitura para ele;
- o painel na parte de baixo tem pausar, frase anterior/próxima, velocidade e voz. A voz é lembrada por idioma
  (sites em inglês usam automaticamente uma voz em inglês, por exemplo);
- ao voltar a uma página que você já estava ouvindo, a leitura continua de onde parou
  (para recomeçar: botão direito → *Ler esta página desde o início*).

Sem o `instalar-extensao.bat`, basta deixar o programa aberto pelo `iniciar.bat` (ou `iniciar.bat --no-browser`,
para não abrir a aba do app). Em *Opções* da extensão há um botão para testar a conexão.
Páginas internas do navegador (`chrome://…`, loja de extensões) e o visualizador de PDF do navegador não podem ser lidos
pela extensão — para PDFs, abra o arquivo no próprio Leitor Offline.

## Limitações

- O OCR pode errar em digitalizações de baixa qualidade, tortas ou manuscritas.
- Gerar MP3 com a voz natural (Kokoro) leva tempo em PCs mais fracos; enquanto isso, a leitura ao vivo fica mais lenta.
- A voz natural (Kokoro) usa mais processador; em PCs fracos prefira as vozes rápidas.

## Para desenvolvedores

```
python -m pytest tests --ignore=tests/e2e     # testes unitários e de API
python -m pytest tests/e2e                    # ponta a ponta: app + extensão num Chromium real
                                              # (precisa de: pip install pytest playwright && python -m playwright install chromium)
```
A extensão tem ID fixo (`ahlmjhblhblekacfihhajfboiakiacel`, pela `key` do manifest) para o host nativo
(`nativo/`) poder reconhecê-la. Variável `LEITOR_DADOS` troca a pasta de dados (usada nos testes).
Licenças das vozes: Kokoro (Apache-2.0), Piper cadu/faber (CC0).
