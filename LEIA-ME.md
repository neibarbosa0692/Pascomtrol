# Pascomtrol — projeto-fonte

Servidor local em Python para controlar tarjas, momentos da celebração e textos exibidos na tela do OBS por meio de HTTP + Server-Sent Events (SSE).

## Relação com o servidor V2 original

O executável `referencia/PascomServer-V2-original.exe` foi preservado para comparação e retorno à versão já testada. O código `server.py` é uma **reconstrução compatível**, não uma extração nem uma cópia comprovada do código-fonte original V2.

Não substitua o executável V2 em uso antes de testar esta versão em uma máquina separada ou em horário sem transmissão.

## Estrutura

- `server.py` — servidor HTTP multithread, API de comandos, estado visual e distribuição SSE.
- `web/controle.html` — painel de controle.
- `web/tela.html` — tela transparente do OBS.
- `web/controle_Animacoes.html` e `web/tela_Animacoes.html` — versões alternativas com animações, mantidas como referência; não são as páginas padrão.
- `config/config.json` — nome, host e porta.
- `requirements.txt` — PyInstaller, necessário somente para gerar o executável.
- `executar.bat` — execução pelo Python.
- `build.bat` — compilação do EXE.
- `LIBERAR-FIREWALL.bat` — regra TCP 8787 para rede privada.
- `referencia/PascomServer-V2-original.exe` — executável anterior preservado.

## Melhorias nesta revisão

- O servidor mantém em memória a última cor litúrgica, a tarja ativa, a leitura ativa e as configurações de animação recebidas.
- Quando o OBS abre ou reconecta ao fluxo SSE, o servidor reapresenta o estado visual atual automaticamente.
- Foi criado o endpoint `GET /api/state` para consultar o estado atual.
- O endpoint de saúde `GET /api/health` informa também quantas telas estão conectadas.
- O servidor trata erros de configuração de porta e falhas ao ocupar a porta com mensagens mais claras.
- O servidor anuncia o endereço fixo `pascomtrol.local` por mDNS, mantendo o IP local como alternativa. O nome pode ser alterado em `config/config.json` no campo `nome_local`.
- O caminho dos arquivos web é validado para impedir acesso a arquivos fora da pasta `web`.

**Persistência:** o progresso dos Momentos é salvo em `config/moments_state.json` e sincronizado entre os painéis conectados por SSE. O arquivo é gravado de forma atômica. Ao reiniciar o servidor, o momento ativo e os itens concluídos são recuperados; se havia um momento no ar, sua tarja é reapresentada ao OBS.

## Executar em modo de desenvolvimento

1. Instale Python 3.11 ou 3.12 no Windows.
2. Extraia o projeto para uma pasta fixa.
3. Execute `executar.bat`.
4. No computador do OBS, abra `http://localhost:8787`.
5. No OBS, adicione uma Fonte de Navegador com `http://localhost:8787/tela.html`.
6. Em outro dispositivo da mesma rede, tente primeiro `http://pascomtrol.local:8787`. Se o dispositivo não resolver nomes mDNS, use o endereço IP local mostrado no terminal, por exemplo `http://192.168.x.x:8787`.

## Gerar o executável

Execute `build.bat). O PyInstaller produzirá `release/PascomServer.exe`, junto com as pastas `web` e `config`. Mantenha essas pastas ao lado do executável. Alterações em HTML, CSS e JavaScript não exigem recompilar o servidor.

## Protocolo

- `GET /` e `GET /controle.html`: painel.
- `GET /tela.html`: tela OBS.
- `GET /api/health`: disponibilidade e número de telas conectadas.
- `GET /api/state`: estado visual atual em JSON.
- `GET /api/moments`: progresso compartilhado dos momentos.
- `POST /api/moments`: atualiza o momento ativo e a lista de momentos concluídos; persiste em `config/moments_state.json` e transmite a alteração aos painéis conectados.
- `GET /api/moments`: progresso compartilhado dos momentos.
- `POST /api/moments`: salva o momento ativo e a lista de momentos concluídos; o servidor grava em `config/moments_state.json` e transmite a atualização aos painéis conectados.
- `POST /api/command`: recebe comandos JSON com campo `type`.
- `GET /events`: fluxo SSE com eventos em tempo real e replay do estado atual na conexão.

Comandos conhecidos: `SHOW_LOWER_THIRD`, `HIDE_LOWER_THIRD`, `SHOW_READING`, `HIDE_READING`, `SET_COLOR` e `SET_ANIMATION_SETTINGS`. Comandos são encaminhados sem transformação para manter compatibilidade com as páginas.

## Roteiro de testes antes de usar ao vivo

1. Inicie o servidor e abra o painel no computador.
2. Abra `/tela.html` no OBS e confirme que a conexão SSE funciona.
3. Exiba e oculte uma tarja personalizada.
4. Exiba uma leitura, avance e volte os blocos, depois oculte.
5. Com uma tarja ativa, feche e reabra a Fonte de Navegador do OBS. A tarja ativa deve reaparecer.
6. Repita a reconexão com uma leitura ativa.
7. Abra `/api/health` e `/api/state` para conferir os dados retornados.
8. Teste também em celular/tablet na mesma rede.
9. Só depois gere o EXE e repita os testes com o pacote compilado.

## Acesso simples e rede local

O painel permanece sem senha e sem etapas extras de autenticação, conforme a proposta de facilitar o acesso. O servidor anuncia `pascomtrol.local` usando mDNS (zeroconf), na mesma rede local. Em redes que bloqueiam multicast ou em dispositivos sem suporte a mDNS, o nome pode não funcionar; nesse caso, use o IP exibido no terminal. O nome fixo não depende de o IP permanecer igual: o servidor anuncia o endereço atual sempre que inicia.

O servidor foi pensado para uma rede local privada confiável e não implementa TLS ou permissões por usuário. Não encaminhe a porta 8787 para a internet e evite redes Wi-Fi públicas ou compartilhadas. O firewall deve liberar a porta somente no perfil de rede privada.

## Próximas etapas recomendadas

- Persistir o roteiro dos momentos no servidor para sincronizar vários controles.
- Validar o acesso por `pascomtrol.local` em Windows, Android e iPhone/iPad, além do acesso alternativo por IP.
- Consolidar as versões com animações após validar a reconexão e o replay do estado.
