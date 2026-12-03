# Como colocar o PhysicFlix no GitHub e gerar o instalador por lá

Uma vez feito, cada envio para o GitHub gera o `PhysicFlix-Setup-x.y.z.exe` (e a versão portátil) numa máquina Windows do próprio GitHub.

## 1. Criar o repositório (uma vez)

1. Entre em <https://github.com/new> com a sua conta.
2. **Repository name:** `PhysicFlix`. Escolha **Public** ou **Private**. Veja a observação no fim sobre os minutos do Actions.
3. **Não** marque "Add a README", ".gitignore" nem "license": o projeto já tem esses arquivos.
4. Clique em **Create repository**.

## 2. Instalar o Git (uma vez)

No Terminal do Windows:

```
winget install -e --id Git.Git
```

Feche e abra o Terminal de novo. Na primeira vez, diga ao Git quem é você:

```
git config --global user.name "Seu Nome"
git config --global user.email "seu-email-do-github@exemplo.com"
```

Se preferir usar janelas em vez de comandos, o **GitHub Desktop** (`winget install -e --id GitHub.GitHubDesktop`) faz os mesmos passos: *File › Add local repository* (escolha a pasta), depois *Publish repository*.

## 3. Enviar o projeto (uma vez)

Antes do primeiro envio, dê dois cliques em **preparar-github.bat**. Ele copia o workflow para `.github\workflows\`, que é a pasta onde o GitHub procura (o arquivo fica guardado em `github-workflow\`).

```
cd "%USERPROFILE%\Desktop\PhysicFlix"
git init
git add .
git commit -m "PhysicFlix 2.1.0"
git branch -M main
git remote add origin https://github.com/SEU-USUARIO/PhysicFlix.git
git push -u origin main
```

Na primeira vez, o Git abre uma janela para você entrar na conta do GitHub.

O `.gitignore` deixa de fora o seu acervo (`data/`), os filmes da pasta `filmes/`, as ferramentas baixadas e os builds. Só o código vai para o GitHub.

## 4. Gerar o instalador

- **A cada envio para a `main`**, o GitHub monta o app para conferir se nada quebrou. O resultado aparece em **Actions › (a execução) › Artifacts › PhysicFlix-Windows-…**, sem criar um Release.
- **Versão de teste:** vá em **Actions › Gerar PhysicFlix para Windows › Run workflow**, escolha `teste` e clique em **Run workflow**. Uns 10 minutos depois aparece em **Releases** um *pre-release* `v2.1.0-teste.N` com o instalador e o zip portátil.
- **Versão oficial:** aumente o número no arquivo `VERSION` (ex.: `2.1.1`), envie (`git commit -am "2.1.1"` e `git push`), e rode o workflow com `estavel`. Outro jeito é criar a tag: `git tag v2.1.1` e depois `git push --tags`.

## 5. Mandar alterações depois

```
git add .
git commit -m "o que mudou"
git push
```

## Gerar no seu PC, sem GitHub

Dê dois cliques em `build.bat`. Ele cria `dist\PhysicFlix\PhysicFlix.exe` e o zip portátil. Se o Inno Setup 6 estiver instalado, cria também o instalador (`winget install -e --id JRSoftware.InnoSetup`).

## Observações

- **Minutos do Actions:** em repositório **público**, o Actions é gratuito e sem limite. Em repositório **privado**, a conta gratuita tem 2.000 minutos por mês, e as máquinas Windows contam em dobro. Cada build leva uns 10 minutos, então dá para umas 100 builds por mês.
- **Aviso do Windows:** o instalador não tem assinatura digital, então o Windows SmartScreen pode avisar "Editor desconhecido". Clique em *Mais informações › Executar assim mesmo*. Assinar exige comprar um certificado de código.
- **Ferramentas de disco:** o instalador **não** leva ffmpeg, dvdauthor, spumux, mkisofs nem tsMuxeR dentro dele. O app baixa essas ferramentas das fontes oficiais na primeira abertura, conferindo o SHA-256. O build fixa esses hashes em `tools/pinned.json`, que vai dentro do app. Assim você não redistribui software GPL e não precisa cumprir as obrigações da licença.
