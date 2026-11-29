# COMADESMA Maranguape

## Rodar no computador

Abra um terminal na pasta `sitecomadesma`. Use Python 3; não precisa instalar pacotes.

```sh
python3 server.py set-password
python3 server.py
```

Na primeira linha, escolha e confirme uma senha com pelo menos 12 caracteres. Abra `http://127.0.0.1:8000` no navegador. Clique em **Entrar** e use o usuário `root` com a senha que acabou de definir. Esse é o usuário do painel, não do sistema operacional.

No painel é possível publicar, editar e excluir notícias. Preencha o título, a descrição e escolha uma imagem JPG, PNG ou WebP de até 5 MB. A página inicial mostra as quatro notícias mais recentes; quando houver mais de quatro, **Todas as notícias** expande a lista. Clique no título para abrir a descrição completa.

As publicações e o cadastro do administrador ficam em `data/comadesma.sqlite3`. Faça backup desse arquivo e não o publique nem o envie para o Git. Para redefinir a senha, rode `python3 server.py set-password` novamente; as sessões anteriores serão encerradas. O arquivo `index.html` ainda abre como prévia visual, mas o painel e as notícias só funcionam pelo endereço do servidor.

O servidor escuta apenas no computador local e é destinado à demonstração. Antes de publicar na internet, prepare uma implantação com HTTPS, backups e um servidor apropriado para produção. A opção `--secure-cookie` exige HTTPS para a sessão.

## Verificar

```sh
python3 -m unittest -v
```
