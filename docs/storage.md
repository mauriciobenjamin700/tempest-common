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
`tempest_common.errors`.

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
- `BucketRoutedS3Client` recebe qualquer objeto que cumpra
  `BucketCredentialLike`.
