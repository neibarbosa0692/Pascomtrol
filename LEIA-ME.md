# Pascomtrol — Projeto-fonte reconstruído

Este pacote contém uma implementação-fonte em Python do servidor local, compatível com o protocolo HTTP + Server-Sent Events (SSE) usado pelas páginas incluídas.

## Atenção: relação com o servidor V2 original

O executável original `PascomServer.exe` foi preservado em `referencia/` apenas para permitir retorno à versão que já foi testada. O código-fonte original que gerou aquele EXE não estava disponível nos arquivos recebidos. Portanto, `server.py` é uma **reconstrução compatível**, não uma extração nem uma cópia comprovada do código original V2. Não substitua o EXE original em uso antes de testar esta reconstrução.

## Estrutura

- `server.py` — servidor HTTP multithread com endpoint de comandos e distribuição SSE.
- `web/controle.html` — painel web com comandos para o servidor.
- `web/tela.html` — saída do OBS, consumindo `/events`.
- `config/config.json` — nome, host e porta.
- `requirements.txt` — dependência de empacotamento; o servidor em si usa apenas Python padrão.
- `executar.bat` — executa diretamente pelo Python.
- `build.bat` — instala PyInstaller e compila um EXE independente.
- `LIBERAR-FIREWALL.bat` — cria regra TCP 8787 para rede privada (executar como administrador).
- `referencia/PascomServer-V2-original.exe` — executável anterior para rollback/teste comparativo.

## Executar em modo de desenvolvimento

1. Instale Python 3.11 ou 3.12 no Windows.
2. Extraia esta pasta para um local fixo.
3. Execute `executar.bat`.
4. Abra `http://localhost:8787` no computador do OBS.
5. No OBS, use uma Fonte de Navegador com `http://localhost:8787/tela.html`.
6. Em outro dispositivo da mesma rede, use o endereço IP local mostrado no terminal, por exemplo `http://192.168.x.x:8787`.

## Gerar o executável

Execute `build.bat`. O PyInstaller produzirá `release/PascomServer.exe`, junto com as pastas `web` e `config`. Para manter as páginas editáveis, altere os arquivos em `web/`; não é necessário recompilar o servidor para mudanças HTML/CSS/JS.

## Protocolo implementado

- `GET /` e `GET /controle.html`: entrega o painel.
- `GET /tela.html`: entrega a tela de OBS.
- `GET /api/health`: informa disponibilidade do servidor.
- `POST /api/command`: recebe um objeto JSON com campo `type` e publica o comando aos clientes SSE.
- `GET /events`: fluxo `text/event-stream`; cada mensagem é enviada como `data: {JSON}\n\n`.

Comandos são encaminhados sem transformação, incluindo `SHOW_LOWER_THIRD`, `HIDE_LOWER_THIRD`, `SHOW_READING`, `HIDE_READING`, `SET_COLOR` e `SET_ANIMATION_SETTINGS`.

## Segurança e limitações

Este servidor foi pensado para uso em rede local privada confiável. Ele não implementa autenticação, TLS, controle de acesso por usuário ou suporte a exposição direta na internet. Não encaminhe a porta 8787 para a internet. A descoberta automática de `pascom.local` não foi implementada nesta reconstrução; use o IP local.

## Testes realizados ao montar o pacote

O arquivo `server.py` foi validado sintaticamente com Python. Antes de usar numa transmissão real, teste o painel, a conexão SSE e todos os comandos no OBS, preferencialmente mantendo o executável original disponível para retorno imediato.
