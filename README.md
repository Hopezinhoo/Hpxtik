![HPX DONWLOADS](static/capa.jpg)

# HPX DONWLOADS

Cole o link e escolha **Baixar MP4** ou **Baixar MP3**. A transferência começa quando o arquivo estiver pronto. Se o navegador bloquear a transferência automática, use **Salvar novamente**. A interface e o servidor FastAPI usam a mesma origem.

## Rodar com Docker

Na pasta que contém o Dockerfile, execute `docker compose up --build`. Abra http://localhost:3000 . Para encerrar use `docker compose down`.

## Rodar sem Docker

Use Python 3.12, Node.js 24 e FFmpeg com FFprobe no PATH. Na pasta do projeto, em Linux ou macOS, execute

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app:app --port 3000 --host 127.0.0.1 --workers 1 --no-access-log
```

Em Windows, ative com `.venv\\Scripts\\Activate.ps1`. Os testes locais rodam com `python -m unittest -v`.

## O que está disponível

- TikTok consulta o TikWM, inclusive para links curtos. Se essa consulta falhar, tenta obter o vídeo público com yt-dlp.
- Instagram usa yt-dlp e o player público. Quando necessário, consulta o DownloadGram e depois o SnapInsta. FFprobe confere a presença de vídeo e de áudio.
- YouTube aceita links de vídeo, Shorts e youtu.be. Consulta [yt-dl](https://github.com/mauricegift/yt-dl) e usa yt-dlp com Node.js como alternativa. A demonstração da Gifted Tech é para testes. Para produção, configure sua instância com `HPX_YTDL_URL` ou deixe a variável vazia para desativar. Não há suporte a transmissões em andamento, conteúdo privado ou DRM.
- Spotify identifica a faixa. O servidor tenta obter áudio pelo Spowload e depois pelo SoundCloud, verificando a duração. O MP3 vem de uma fonte externa e pode ser outra edição. A busca pode falhar quando não há uma faixa completa.
- O conversor aceita arquivos de áudio e vídeo próprios. O processamento ocorre no servidor e requer o envio do arquivo. Use conteúdo autorizado.
- Até 250 MiB e 60 minutos. O histórico de links fica no navegador. Arquivos temporários duram cerca de 15 minutos após o processamento. Não use os links temporários de download como armazenamento.

## Alternativa do Instagram para uso pessoal

Se os métodos diretos não retornarem um vídeo, o servidor consulta [DownloadGram](https://www.downloadgram.org/) e, em caso de falha, [SnapInsta](https://snapinsta.com.br/) na mesma busca. Isso vale tanto para Buscar como para os atalhos MP3 e MP4. O HPX remove os parâmetros de compartilhamento, aceita apenas vídeos de servidores de mídia do Instagram e do Facebook e verifica os formatos com FFprobe. O texto de uma publicação, os cookies e as credenciais do usuário não são enviados.

O formulário gratuito do site pode mudar. Não há garantia de uma API pública estável. O HPX limita as chamadas ao SnapInsta a três por dia UTC por instância, contando as tentativas com erro. O contador em `.state` contém somente dia e total. Para o mesmo link, o HPX pode reutilizar um vídeo já verificado enquanto estiver disponível no servidor. A escolha de MP3 ou MP4 após uma busca não consome outra consulta. A cota dos serviços externos pode mudar.

Defina `HPX_SNAPINSTA=0` para desativar a consulta automática. A integração é voltada à prévia privada. Antes de disponibilizar um serviço público ou comercial, desative a opção ou obtenha autorização do provedor e verifique as condições de uso.

## API de vídeo opcional

O [yt-dlp](https://github.com/yt-dlp/yt-dlp) é o extrator principal do YouTube e Instagram. Para adicionar uma segunda tentativa com uma instância própria de [Cobalt v11](https://github.com/imputnet/cobalt), rode na pasta do projeto

```sh
docker compose -f compose.yaml -f compose.cobalt.yaml up --build
```

Isso cria um serviço interno sem publicar a porta do Cobalt. Para encerrar use `docker compose -f compose.yaml -f compose.cobalt.yaml down`. A instância interna depende da mesma conectividade às plataformas que o servidor HPX. Se o provedor bloquear o YouTube, o serviço também pode falhar.

Se já opera uma instância própria compatível, configure `COBALT_API_URL` com sua origem HTTPS e, se necessário, `COBALT_API_KEY` no ambiente do servidor. Use apenas o compose.yaml principal nesse caso. Nunca coloque essas credenciais no JavaScript ou no repositório. O servidor aceita apenas arquivos do endpoint /tunnel na mesma origem da API. O teste de integração usa respostas simuladas e um MP4 gerado por FFmpeg.

A ideia de procurar áudio em outra plataforma pelo link do Spotify segue o [spotDL](https://github.com/spotDL/spotify-downloader). Esta implementação não depende do spotDL. Só salve conteúdo próprio ou com autorização para baixar.

## Hospedagem

A capa de compartilhamento está em `static/capa.jpg` e o ícone em `static/icon.png`. Defina `HPX_PUBLIC_URL` com a origem HTTPS pública quando o proxy não preservar a origem. O arquivo `render.yaml` configura um serviço Docker no Render com as demonstrações do yt-dl e SnapInsta desativadas. Configure sua própria instância yt-dl quando necessário.

Para publicar, use um serviço com Docker, HTTPS e acesso de saída às plataformas. Aponte a raiz do domínio à porta 3000 ou defina PORT. O GitHub Pages sozinho não executa o servidor. Depois da publicação, os dois endereços antigos podem ser substituídos por redirecionamentos à mesma URL.

Use um processo por instância. Tarefas e mídias são locais. Para uso público, configure no proxy reverso limites por IP, limite de corpo, tempo de envio e cota de disco. Mantenha o FFmpeg e o yt-dlp atualizados, em um contêiner sem acesso a dados internos, e restrinja saídas para redes privadas. Verifique os termos do TikWM e das plataformas antes de publicar.
