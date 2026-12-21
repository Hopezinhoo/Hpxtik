# HPX DONWLOADS

[![Capa do HPX](./capa.jpg)](https://hopezinhoo.github.io/Hpxtik/)

[Abrir o site](https://hopezinhoo.github.io/Hpxtik/)

O site roda no GitHub Pages. Para links públicos do TikTok e do Instagram, o navegador consulta o TikWM e o DownloadGram, respectivamente. A disponibilidade dos arquivos depende desses serviços. Para YouTube e Spotify, o navegador envia apenas o identificador à API do HPX no ChatGPT Sites. A API consulta o Gifted ou o Spowload e entrega o arquivo ao navegador. O HPX verifica o formato e a duração antes de salvar. O YouTube oferece MP4 e MP3. O Spotify oferece MP3.

A conversão de arquivos locais e a extração do áudio de vídeos acontece no navegador com FFmpeg WebAssembly, carregado sob demanda. O arquivo escolhido permanece no aparelho. Arquivos grandes podem exceder a memória do celular.

Use apenas conteúdo que você tenha permissão para baixar.

## Desenvolvimento

Execute `python3 -m http.server 8000` nesta pasta e acesse http://localhost:8000/. O GitHub Pages publica a raiz da branch `main`.

A [versão alternativa com servidor](https://github.com/Hopezinhoo/Hpxtik/tree/hpx-downloads) usa Python e FFmpeg e precisa de hospedagem compatível.

A API de mídia aceita requisições da origem https://hopezinhoo.github.io. Para testar os dois serviços em desenvolvimento, use uma cópia da API com a origem local configurada. O limite de arquivo é de 125 MB.
