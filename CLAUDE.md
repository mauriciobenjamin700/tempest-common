# CLAUDE.md — tempest-common

Pacote PyPI público com os utilitários **sem framework** que o
`tempest-fastapi-sdk` e o `tempest-agents` compartilham (issue #1099 do SDK).
Segue as regras do SDK — leia o `CLAUDE.md`, o `tests/CLAUDE.md` e o
`docs/CLAUDE.md` de
`/home/mauriciobenjamin700/projects/my/packages/tempest-fastapi-sdk` — e o
global. Aqui fica só o que difere.

## O que é diferente do SDK

- **Nenhum import de framework.** Nada de `fastapi`, `starlette`,
  `sqlalchemy` ou `alembic`, nem transitivo. Guard:
  `tests/test_no_framework_import_guard.py` (subprocesso com `meta_path`
  bloqueando os quatro). Base é só `pydantic`, `httpx`, `typing-extensions` e `tzdata` (dados
  puros, para os fusos); Pillow no `[image]`.
- **Os nomes públicos são os do SDK**, e o SDK reexporta **os mesmos
  objetos**. Renomear aqui quebra o SDK: trate como quebra de API.
- **Estado compartilhado mora aqui:** `request_id_ctx` (o middleware do SDK
  escreve, o `HTTPClient` lê), o `threading.local` de
  `lifecycle/model.py` e a trava `_root_configured` de `logging/config.py`
  (o `configure_root_once` lê; a suíte do SDK escreve nela pelo módulo do
  common), os dois registros de `tempest_common/errors/factories.py`
  (`_FACTORIES` por kind e `_CLASS_FACTORIES` por classe), que o SDK e o
  `tempest-agents` preenchem, o `layer_timings_ctx` de `metrics/timing.py`
  (o `AccessLogMiddleware` do SDK abre o escopo, o `timed` soma nele), o
  registro `_DESCRIBERS` de `redaction/exceptions.py` (tipo de exceção ->
  resumo seguro), o `_registered_keys` de `redaction/url_redaction.py` e o
  conjunto `_BACKGROUND_TASKS` de `lifecycle/background.py`. Nunca duplique
  esses objetos no SDK.
- **Raiz exporta só `__version__`.** Nome público sai do subpacote
  (`tempest_common.http`, `.schemas`...), com `from x import Y as Y` +
  `__all__`.
- **Sem depreciação ainda.** Enquanto for 0.x e só o SDK/tempest-agents
  consumirem, mudança de nome se coordena com os dois na mesma rodada.
- **Teste de exemplo de doc roda de verdade:** `tests/test_docs_examples_guard.py`
  executa cada bloco `python` de `docs/`, confere o `print(...)  # saída` e
  passa `mypy --strict` nos blocos.
- **Pytest com `-n auto`** (no `pyproject.toml`), sem a matriz de extras do SDK.

## Release

Igual ao SDK, local: `make release VERSION=X.Y.Z SUBJECT="..."` →
`git push origin main && git push origin vX.Y.Z` → `make publish
VERSION=X.Y.Z` → `make docs-deploy`. O token do PyPI do projeto
`tempest-common` é digitado no prompt oculto ou chega por uma linha do
stdin, nunca exportado:
`grep -oP '^UV_PUBLISH_TOKEN_TEMPEST_ACCOUNT=\K.*' ~/.config/tempest/pypi.env | make publish VERSION=X.Y.Z`.
O script recusa começar com `UV_PUBLISH_TOKEN` no ambiente (também com
`DRY_RUN`), lê o token antes do primeiro subprocesso e o entrega só ao
`uv publish`; todo outro filho nasce sem a variável e com `/dev/null` no
stdin, e o smoke instala as dependências de um `uv export --locked` com
`--require-hashes` e a wheel com `--no-deps`. Guards:
`tests/test_publish_guard.py` e `tests/test_publish_token_guard.py`.
`make publish DRY_RUN=1` ensaia sem token e só avisa
(não recusa) quando a tag ainda não está no `origin`. Sem
`.github/workflows/` e sem Dependabot (`tests/test_release_flow_guard.py`);
o Actions do repo fica ligado só para o `pages-build-deployment` do Pages.
