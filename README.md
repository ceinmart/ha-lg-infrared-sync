<!--
Versão: v2
Alterado em: 2026-12-29 13:15 -03:00
Criado em: 2026-12-29 12:05 -03:00
Criado por: Codex (ChatGPT)
Projeto / pasta: ha-lg-infrared-sync
Finalidade: Instalação, limites e validação da sincronização manual.
-->

# LG Infrared + SmartThinQ Sync 0.2.0

Importa o estado de um ar-condicionado SmartThinQ para a entidade de climatização LG Infrared do Home Assistant. A ação consulta a SmartThinQ sob demanda e atualiza a memória local do LG IR sem chamar o emissor. O estado IR continua presumido. Uma leitura da nuvem não confirma a execução de comandos físicos.

**Compatibilidade testada em isolamento:** Home Assistant Core 2026.12.2, contrato de estado da SmartThinQ 0.43.0 e Celsius. A integração personalizada usa o mesmo domínio da nativa e delega ao Core os fluxos de configuração, os acessórios e os emissores. Depende de APIs internas. Verifique os testes e a compatibilidade a cada atualização.

[Versão 0.2.0](https://github.com/ceinmart/ha-lg-infrared-sync/releases/tag/v0.2.0) · [Histórico](CHANGELOG.md) · [Versões](https://github.com/ceinmart/ha-lg-infrared-sync/releases) · [Testes](tests/test_sync.py)

## Instalação e reversão

1. Registre as versões e faça backup das configurações. Confira as automações que reagem a alterações de estado, pois elas podem executar ações independentes.
2. Pelo Marketplace, adicione o repositório desta integração como repositório personalizado, categoria Integração. Confira a substituição de LG Infrared e reinicie o HA em janela autorizada. Mantenha as entradas e dispositivos existentes.
3. Associe um único climate LG IR e um único climate SmartThinQ à mesma área. Confirme que ambos estão disponíveis. É necessário acesso de controle às duas entidades.
4. Em Ferramentas de desenvolvedor, execute a ação manual abaixo. Substitua os IDs fictícios pelos reais. A ação não muda o intervalo de consulta da SmartThinQ.

```yaml
action: lg_infrared.sync_state
data:
  entity_id: climate.exemplo_ir
  source_entity: climate.exemplo_smartthinq
```

Para reverter, remova apenas o pacote personalizado pelo Marketplace, mantenha as entradas LG Infrared e reinicie. Verifique os IDs e a disponibilidade dos aparelhos. A implementação nativa pode arredondar a temperatura na restauração.

## Alternativa LG oficial

Após falha, o usuário pode confirmar a inclusão de `official_entity: climate.exemplo_oficial` junto com o par original. Esse parâmetro seleciona os dados locais da LG oficial sem consulta externa. A fonte precisa pertencer à mesma área ou estar sem área. Neste último caso, confira explicitamente o vínculo do aparelho. A leitura pode estar desatualizada. O retorno informa `official`, a hora de importação e `source_reported`. Oscilação ligada vira swing. Oscilação desligada não indica uma posição específica e mantém o campo IR anterior sem confirmação.

## Contrato da ação

O retorno opcional e o atributo `last_smartthinq_import` contêm a entidade de origem, horário do reporte do HA, valores importados e nomes de campos preservados. São o registro da última importação aceita, mesmo após comandos posteriores. O horário não é uma medição do relógio do aparelho.

- O modo precisa ser representável. A importação de desligado preserva o último modo ligado. Modos incompatíveis, como heat_cool, cancelam a importação.
- A temperatura configurada aceita fração na faixa do aparelho. Os comandos posteriores que precisam transmitir temperatura inteira arredondam para cima. Uma interface que deseje perguntar ao usuário deve enviar o inteiro escolhido antes de formar o comando. Este pacote não inclui a interface.
- LOW_MID e MID_HIGH correspondem a medium_low e medium_high. Velocidades sem equivalência comprovada, como diffuse, são preservadas no destino.
- As aletas têm seis posições verticais e cinco horizontais, além de oscilação, parada e meias faixas horizontais. Ausências e valores sem correspondência preservam o campo IR. Temperatura ambiente, UVnano e outros acessórios não são importados.
- Se o alvo mudar durante a consulta, estiver ocupado, ficar indisponível ou a SmartThinQ repetir o mesmo objeto de estado ou retornar um estado vazio, a ação falha. Não há repetição automática pela ação. O cliente SmartThinQ pode fazer chamadas de telemetria, autenticação, filtro e novas tentativas internas. Um objeto novo não garante que os servidores LG estejam com os dados atualizados.
- A integração não programa sincronizações. Nenhum código de emissão IR é executado pelo caminho de importação. Comandos de climatização normais continuam podendo transmitir.

## Validação

Em ambiente isolado com as dependências do Core e do LG Infrared instaladas, execute a partir da raiz:

```sh
python -m unittest discover -s tests -v
```

O teste usa fonte e emissor simulados. Inclui o registro de serviços e a máquina de estados do Core, tratamento de respostas antigas, permissões, indisponibilidade, retomada e formação do comando seguinte. O teste não acessa uma conta LG.

## Licença

[Apache 2.0](LICENSE.md). Ícones e traduções de LG Infrared provenientes do [Home Assistant Core 2026.12.2](https://github.com/home-assistant/core/tree/2026.12.2/homeassistant/components/lg_infrared), copyright dos colaboradores do Home Assistant. A plataforma climate adapta a seleção de entidades e o preparo dos comandos dessa versão.
