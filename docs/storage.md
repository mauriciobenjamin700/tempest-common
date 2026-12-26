---
description: "Armazenamento de objetos sem framework: AsyncS3Client e BucketRoutedS3Client (extra [s3]), LocalObjectStorageClient com criptografia (extra [storage-encryption]) e tus 1.0.0."
---

# Storage

`tempest_common.storage` reúne os primitivos de armazenamento de objetos que
não dependem de FastAPI, Starlette ou SQLAlchemy:

- `AsyncS3Client` e `BucketRoutedS3Client` sobre o cliente `minio`
  (importado de forma lazy no extra `[s3]`);
- `LocalObjectStorageClient` para disco local, com escrita atômica e URLs
  assinadas por `sign_path`;
- `LocalObjectCipher` e as constantes de formato AES-256-GCM (importação
  lazy de `cryptography` no extra `[storage-encryption]`);
- `SubjectObjectStorage`, que põe cada arquivo de um titular sob um
  prefixo só, para exportar e apagar;
- `file_digest`, `object_digest` e `read_file_digest`, o SHA-256 em blocos;
- `UploadStorage`, o protocolo de destino de um upload, com
  `LocalUploadStorage` (uma pasta), `S3UploadStorage` (um bucket) e
  `ObjectUploadStorage` (qualquer client);
- `ObjectStorageClient`, o protocolo que os clients local e S3 cumprem, com
  `copy_storage` e `StoredPathLayout` sobre ele;
- `PresignedPost`, `POST_FILE_FIELD` e os protocolos `DownloadableStore`,
  `BucketCredentialLike` e `TusObjectClient`;
- `tempest_common.storage.tus` com `TusUpload`, `TusStore`, `LocalTusStore`
  e `S3TusStore`;
- as exceções sem framework em `tempest_common.storage.errors`, sempre
  construídas via [`make_error`](errors.md).

As rotas e respostas HTTP (`download_response`, `accel_redirect_response`,
`serve_object`, `object_download_response`, `verify_link`,
`signature_dependency`, `make_local_storage_router` e `make_tus_router`)
ficam no `tempest-fastapi-sdk`.

## Instalação

```bash
uv add tempest-common                          # disco local e tus
uv add "tempest-common[s3]"                    # + minio (AsyncS3Client)
uv add "tempest-common[storage-encryption]"    # + cryptography (criptografia local)
```

## Exemplo completo: disco local e protocolo tus

```python
import asyncio
import tempfile
from pathlib import Path

from tempest_common.storage import LocalObjectStorageClient, ObjectStat
from tempest_common.storage.tus import (
    TusUpload,
    encode_upload_metadata,
    parse_upload_metadata,
)


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client = LocalObjectStorageClient(
            Path(tmp),
            public_url="https://api.example.com",
            signing_secret="example-secret",
            default_bucket="media",
        )
        etag: str = await client.put_object(
            "docs/hello.txt",
            b"hello world",
            content_type="text/plain",
        )
        stat: ObjectStat = await client.stat_object("docs/hello.txt")
        print(stat.size, stat.etag == etag)  # 11 True
        keys: list[str] = await client.list_objects("docs/")
        print(keys)  # ['docs/hello.txt']

    header: str = encode_upload_metadata({"filename": "nota.txt"})
    parsed: dict[str, str] = parse_upload_metadata(header)
    upload = TusUpload(id="u" * 32, length=11, offset=11, metadata=parsed)
    print(upload.completed, upload.filename)  # True nota.txt


asyncio.run(main())
```

## Um tipo só para disco e S3: `ObjectStorageClient`

O serviço usa o disco no notebook e o S3 em produção. `ObjectStorageClient` é o
protocolo que `LocalObjectStorageClient`, `AsyncS3Client` e
`BucketRoutedS3Client` cumprem, então a função anota um tipo e serve aos três:

```python
import asyncio
import tempfile

from tempest_common.storage import LocalObjectStorageClient, ObjectStorageClient


async def save_report(client: ObjectStorageClient, body: bytes) -> bool:
    created: bool = await client.ensure_bucket("reports")
    await client.put_object("2026/12.pdf", body, bucket="reports")
    return created


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client = LocalObjectStorageClient(
            tmp, public_url="https://api.example.com", signing_secret="example-secret"
        )
        print(await save_report(client, b"%PDF"))  # True
        print(await save_report(client, b"%PDF"))  # False


asyncio.run(main())
```

O protocolo tem `bucket_exists`, `ensure_bucket`, `put_object`, `write_stream`,
`stat_object`, `stream_object`, `list_objects`, `remove_object`,
`remove_objects`, `presigned_get_url`, `presigned_put_url` e
`presigned_post_policy`. Objeto ausente é `FileNotFoundError` nos dois.

!!! tip "Chame `ensure_bucket` mesmo em disco"
    No disco, o primeiro `put_object` já cria a pasta do bucket. No S3, gravar
    num bucket que não existe falha. Com o `ensure_bucket` no início, o código
    se comporta igual nos dois.

`ensure_bucket` aguenta vários processos ao mesmo tempo, como os workers de um
serviço subindo juntos: um deles cria o bucket e responde `True`, os outros
respondem `False`.

Para uma função que só lê, anote `ReadableObjectStore` (`stat_object`,
`stream_object` e `list_objects`). Um valor `ObjectStorageClient` entra nela sem
conversão, e também onde a assinatura pede `DownloadableStore`,
`SubjectStorageClient` ou `TusObjectClient`.

## Destino de um upload: `UploadStorage`

Um upload precisa ir para algum lugar, e esse lugar muda: uma pasta no
notebook, um bucket em produção. `UploadStorage` é o protocolo dos dois:

```python
import asyncio
import tempfile
from collections.abc import AsyncIterator

from tempest_common.errors import PayloadTooLargeError
from tempest_common.media import InvalidFileTypeError, sniff_mime
from tempest_common.storage import LocalUploadStorage, UploadStorage


async def body(payload: bytes) -> AsyncIterator[bytes]:
    for start in range(0, len(payload), 4):
        yield payload[start : start + 4]


def is_png(first_chunk: bytes) -> bool:
    return sniff_mime(first_chunk) == "image/png"


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        storage: UploadStorage = LocalUploadStorage(tmp)
        result = await storage.write_stream("docs/a.txt", body(b"hello world"))
        print(result.key, result.size)  # docs/a.txt 11
        try:
            await storage.write_stream(
                "docs/b.txt", body(b"hello world"), max_size_bytes=5
            )
        except PayloadTooLargeError as error:
            print(error.status_code, await storage.exists("docs/b.txt"))  # 413 False
        try:
            await storage.write_stream("a.png", body(b"<html>"), validator=is_png)
        except InvalidFileTypeError as error:
            print(error.status_code, error.code)  # 415 INVALID_FILE_TYPE


asyncio.run(main())
```

- `write_stream` conta os bytes enquanto passam e entrega o primeiro bloco ao
  `validator`; recusa e estouro não deixam arquivo para trás.
- `LocalUploadStorage` recusa chave que sai do diretório base e não tem URL:
  `presigned_url` devolve `None`.
- `S3UploadStorage(client, bucket=...)` grava num bucket e devolve uma URL
  assinada. Ele junta o corpo na memória antes de enviar; para arquivo
  grande, use o `ObjectUploadStorage`, logo abaixo, ou `presigned_put_url`.

### No storage que o resto do serviço usa: `ObjectUploadStorage`

`ObjectUploadStorage` grava por um `ObjectStorageClient`, então o upload cai no
mesmo storage do resto do serviço, com bucket, content type, metadados e link
assinado, em disco ou no S3:

```python
import asyncio
import tempfile
from collections.abc import AsyncIterator

from tempest_common.storage import LocalObjectStorageClient, ObjectUploadStorage


async def body() -> AsyncIterator[bytes]:
    yield b"onnx "
    yield b"weights"


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client = LocalObjectStorageClient(
            tmp, public_url="https://api.example.com", signing_secret="example-secret"
        )
        storage = ObjectUploadStorage(client, bucket="models")
        result = await storage.write_stream(
            "yolo.onnx", body(), content_type="application/x-onnx"
        )
        stat = await client.stat_object("yolo.onnx", bucket="models")
        print(result.size, stat.content_type)  # 12 application/x-onnx


asyncio.run(main())
```

- O corpo passa em blocos. No S3 ele vai antes para um arquivo temporário (até
  1 MiB fica em memória), porque o S3 pede o tamanho antes do primeiro byte.
- Primeiro bloco recusado ou estouro de `max_size_bytes` não grava nada, e um
  objeto que já existia na chave continua lá.
- `exists` só devolve `False` para objeto ausente. Storage fora do ar ou
  credencial recusada levanta.
- `result.path` é sempre `None`: no disco, o arquivo pode estar cifrado. Leia
  pelo client.

Quando o storage é montado antes de o client existir (um router registrado
antes do lifespan), passe uma função. Ela é chamada a cada operação:

```py
storage = ObjectUploadStorage(lambda: app.state.storage, bucket="models")
```

## O caminho que o banco guarda: `StoredPathLayout`

A tabela guarda `/images/7.png` ou `/documents/contrato.pdf`. Declare uma vez em
que bucket cada tipo mora e se ele é público:

```python
import asyncio
import tempfile
from datetime import timedelta

from tempest_common.storage import (
    LocalObjectStorageClient,
    StoredPathKind,
    StoredPathLayout,
)

KINDS: dict[str, StoredPathKind] = {
    "images": StoredPathKind(
        path_prefix="/images/",
        bucket="images",
        public_base_url="https://cdn.example.com/images",
    ),
    "documents": StoredPathKind(path_prefix="/documents/", bucket="private"),
}


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client = LocalObjectStorageClient(
            tmp, public_url="https://api.example.com", signing_secret="example-secret"
        )
        layout = StoredPathLayout(client, KINDS)
        print(await layout.ensure_buckets())  # ['images', 'private']

        photo: str = await layout.save("images", b"...", "image/png", name="7.png")
        print(photo)  # /images/7.png
        print(layout.public_url(photo))  # https://cdn.example.com/images/7.png

        contract: str = await layout.save("documents", b"%PDF", "application/pdf")
        print(contract.startswith("/documents/"))  # True
        print(layout.bucket_of(contract))  # private
        link: str = await layout.link(contract, timedelta(minutes=5))
        print(link.startswith("https://api.example.com/"))  # True

        rows: list[str] = [photo, contract, "/documents/lost.pdf"]
        print(await layout.find_missing(rows))  # ['/documents/lost.pdf']


asyncio.run(main())
```

- `ensure_buckets` cria os buckets que faltam e devolve os que criou. Chame no
  início do serviço: `save` não cria bucket, e o S3 recusa gravar num que não
  existe. Abrir ao público o bucket de um `public_base_url` continua com você.
- `public_url` só responde para tipo com `public_base_url`; para um privado,
  levanta `ValueError`. `link` assina uma URL que expira.
- `save` sem `name` gera um nome aleatório com a extensão do content type.
- `find_missing` lista cada bucket uma vez, não importa quantos caminhos
  recebe.
- Coluna que também guarda valor de fora do layout, como a foto de um provedor
  de login: `find_kind(path)` devolve `None` em vez de levantar, e
  `find_missing(paths, skip_unmatched=True)` ignora esse valor.
- Nome que não serve como chave (`../a`, `a//b`, barra invertida, caractere de
  controle) é recusado com `ValueError`, também quando vem codificado como URL
  (`%2e%2e%2fa`, `a%2fb`). `foto%20da%20mae.png` passa. A mesma regra está em
  `check_object_key`.

Dois tipos podem dividir um bucket, cada um com o seu `key_prefix`. Um público
e um privado, não: o `public_base_url` alcança o bucket inteiro, e a declaração
é recusada com `ValueError`.

## Migrar de um storage para outro: `copy_storage`

O banco guarda a chave do objeto, não a URL. Copiar os objetos e trocar o
client é a migração inteira, do disco para o S3 ou de volta:

```python
import asyncio
import tempfile
from pathlib import Path

from tempest_common.storage import (
    LocalObjectStorageClient,
    StorageCopyReport,
    copy_storage,
)


def open_store(folder: Path) -> LocalObjectStorageClient:
    return LocalObjectStorageClient(
        folder, public_url="https://api.example.com", signing_secret="example-secret"
    )


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        source = open_store(Path(tmp) / "old")
        target = open_store(Path(tmp) / "new")
        await source.put_object("a.txt", b"hello", content_type="text/plain")

        plan: StorageCopyReport = await copy_storage(source, target, dry_run=True)
        print(plan.copied, await target.list_objects())  # ('a.txt',) []

        report: StorageCopyReport = await copy_storage(source, target)
        print(report.copied, report.skipped)  # ('a.txt',) ()

        again: StorageCopyReport = await copy_storage(source, target)
        print(again.copied, again.skipped)  # () ('a.txt',)


asyncio.run(main())
```

- Cada objeto é lido de volta do destino e comparado por SHA-256. Se diferir, a
  cópia ruim é apagada e sai `StorageIntegrityError`, com a chave em
  `failed_keys`. Se a leitura de volta falhar ou for cancelada, a cópia também é
  apagada.
- Interrompeu? Rode de novo: o que já está no destino com o mesmo tamanho é
  pulado, sem ler nenhum dos lados.
- A execução para no primeiro objeto que não consegue copiar, e a última linha
  do erro diz qual foi: `copy_storage stopped at 'docs/a.pdf'`.
- Content type e metadados vão junto, e a origem só é lida.
- Os objetos passam em blocos, um por vez, sem ficar inteiros em memória.
- `print(report.render())` resume a execução em texto.

Uma chamada copia um bucket; use `source_bucket` e `target_bucket` para
escolher. Para uma pasta comum, gravada sem o `LocalObjectStorageClient`, a
origem é `DirectoryObjectSource`:

```py
await copy_storage(DirectoryObjectSource("static/images"), s3, target_bucket="images")
```

### Comparar o conteúdo, não só o tamanho

Use `compare_content=True` na última execução antes de trocar de storage, e
depois de uma execução que morreu no meio. Pelo tamanho, dois objetos passam sem
serem vistos: o que mudou na origem sem mudar de tamanho, e o que um processo
morto gravou no destino e não chegou a conferir. Com a opção, os dois lados são
lidos, e só é pulado o objeto com o mesmo SHA-256:

```python
import asyncio
import tempfile
from pathlib import Path

from tempest_common.storage import LocalObjectStorageClient, copy_storage


def open_store(folder: Path) -> LocalObjectStorageClient:
    return LocalObjectStorageClient(
        folder, public_url="https://api.example.com", signing_secret="example-secret"
    )


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        source = open_store(Path(tmp) / "old")
        target = open_store(Path(tmp) / "new")
        await source.put_object("a.txt", b"hello")
        await copy_storage(source, target)

        await source.put_object("a.txt", b"HELLO")
        by_size = await copy_storage(source, target)
        print(by_size.copied)  # ()

        by_content = await copy_storage(source, target, compare_content=True)
        print(by_content.copied)  # ('a.txt',)

        audit = await copy_storage(source, target, dry_run=True, compare_content=True)
        print(audit.copied, audit.skipped)  # () ('a.txt',)


asyncio.run(main())
```

Com `dry_run=True` junto, a chamada é uma auditoria: `copied` lista o que falta
ou difere no destino, e nada é gravado.

### O que não vai igual

Leia antes de migrar para ou a partir do S3:

- **Cabeçalhos do S3.** `Cache-Control`, `Content-Disposition` e
  `Content-Language` ficam para trás. Um objeto gravado com
  `Content-Encoding: gzip` chega descompactado e sem esse cabeçalho.
- **Metadados.** O S3 devolve o nome em minúsculas e recusa valor fora do ASCII:
  um `filename` igual a `ação.pdf`, que o disco aceita, para a cópia com
  `ValueError`.
- **Chaves.** O S3 guarda `a` e `a/b` no mesmo bucket; no disco, `a` seria
  arquivo e pasta, e a cópia para com `FileExistsError`. Chave que o client
  local recusa, como `a//b`, para com `ValueError`.
- **Origem criptografada.** Abra o client local com as `encryption_keys`. Sem
  elas, o que chega ao destino é o texto cifrado, sem erro.
- **Espaço em disco.** Para o S3, cada objeto passa antes por um arquivo
  temporário: a pasta temporária (`TMPDIR`) precisa caber o maior deles.

## Arquivos por titular: `SubjectObjectStorage`

Apagar os dados de uma pessoa inclui os arquivos dela. Achar "tudo que é da
usuária 7" num bucket só funciona quando a chave diz isso, então
`SubjectObjectStorage` grava tudo em `<prefix>/<titular>/<nome>`:

```python
import asyncio
import tempfile

from tempest_common.storage import LocalObjectStorageClient, SubjectObjectStorage


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client = LocalObjectStorageClient(
            tmp, public_url="https://api.example.com", signing_secret="example-secret"
        )
        storage = SubjectObjectStorage(client, prefix="users")
        print(await storage.put(7, "docs/rg.pdf", b"%PDF-"))  # users/7/docs/rg.pdf
        await storage.put(77, "avatar.png", b"png")
        print(await storage.names(7))  # ['docs/rg.pdf']
        print(await storage.delete_all(7))  # 1
        print(await storage.names(77))  # ['avatar.png']


asyncio.run(main())
```

- O prefixo termina em `/`: apagar o titular `7` não toca no `77`.
- `delete_all` lista o prefixo e apaga em lote. Se o store recusar alguma
  chave, levanta `SubjectErasureError` com as chaves em `errors`; as outras
  já foram apagadas.
- `read(titular, nome, max_bytes=limite + 1)` confere um upload direto sem
  trazer o arquivo inteiro: se vierem mais de `limite` bytes, ele é grande
  demais.
- `presign`, `presign_put` e `presign_post` assinam sempre sob o prefixo do
  titular. Nome com `..` ou `/` no começo é `ValueError`.

## Digest: `read_file_digest`, `file_digest`, `object_digest`

As três devolvem `(sha256, tamanho)` lendo em blocos de 1 MiB:

```python
import hashlib
import tempfile
from pathlib import Path

from tempest_common.storage import read_file_digest

with tempfile.TemporaryDirectory() as tmp:
    model = Path(tmp) / "model.onnx"
    model.write_bytes(b"weights")
    sha256, size = read_file_digest(model)
    print(sha256 == hashlib.sha256(b"weights").hexdigest(), size)  # True 7
```

- `read_file_digest` é síncrona e lê o arquivo a cada chamada. De código
  async, chame por `asyncio.to_thread`.
- `file_digest(path)` e `object_digest(client, bucket, key)` são async e
  guardam o primeiro resultado no processo. Use só para conteúdo **imutável**:
  um arquivo reescrito no mesmo caminho continua devolvendo o digest antigo.

## Erros sem framework

Os módulos levantam sempre por `make_error`, preservando o `code` e a
categoria HTTP do SDK:

| Classe | Categoria | HTTP | `code` |
| --- | --- | --- | --- |
| `StorageError` | `TempestError` | `502` | `STORAGE_ERROR` |
| `StorageUnavailableError` | `StorageError` | `503` | `STORAGE_UNAVAILABLE` |
| `StorageObjectNotFoundError` | `StorageError`, `NotFoundError`, `FileNotFoundError` | `404` | `STORAGE_OBJECT_NOT_FOUND` |
| `StorageIntegrityError` | `TempestError` | `500` | `STORAGE_INTEGRITY_ERROR` |
| `IntegrationDisabledError` | `TempestError` | `503` | `INTEGRATION_DISABLED` |
| `TusInvalidHeaderError` | `InvalidInputError` | `400` | `TUS_HEADER_INVALID` |

`write_stream` reutiliza `PayloadTooLargeError` (`413`, `FILE_TOO_LARGE`) de
`tempest_common.errors`, e o `write_stream` de um `UploadStorage` levanta
também `InvalidFileTypeError` (`415`, `INVALID_FILE_TYPE`) de
[`tempest_common.media`](media.md).

## Migrar para criptografia em repouso

`encrypt_existing()` cifra os objetos que já estavam no disco quando
`encryption_keys` foi ligado. Os bytes desses objetos são os que o uploader
mandou, então começar com a mágica `TFSDKENC` não prova nada: um objeto só
conta como cifrado quando o cabeçalho é válido **e** o primeiro bloco
autentica com uma chave do anel. Cabeçalho que não é do formato vira
plaintext e é cifrado. Cabeçalho bem formado que não verifica (id de chave
fora do anel, bloco forjado) não é pulado nem cifrado de novo — pode ser
objeto legítimo de uma chave aposentada.

Um objeto que falha não para a varredura: `encrypt_existing()` e
`reencrypt()` processam todos os outros e, no fim, levantam
`StorageIntegrityError` com `failed_keys`, a tupla das chaves que ficaram
para trás. As chaves não vão para `details`, então não chegam a uma resposta
HTTP montada a partir dele.

## Recapitulando

- Base sem extra: disco local (`LocalObjectStorageClient`) e `tus`
  (`LocalTusStore`, `S3TusStore`).
- `[s3]` traz `minio` sob demanda para `AsyncS3Client` e
  `BucketRoutedS3Client`.
- `[storage-encryption]` traz `cryptography` sob demanda para
  `encryption_keys`.
- `ObjectStorageClient` é o tipo a anotar: serve ao disco e ao S3.
- `ObjectUploadStorage` recebe uploads, `StoredPathLayout` traduz os caminhos do
  banco e `copy_storage` migra de um storage para outro.
- `BucketRoutedS3Client` recebe qualquer objeto que cumpra
  `BucketCredentialLike`.
