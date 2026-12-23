# Controle do Monitor

Ajusta brilho, contraste, nitidez e cores do **monitor externo** no Linux, sem tocar nos botões dele. Também controla o brilho da tela do notebook.

A comunicação usa DDC/CI, por meio do [`ddcutil`](https://www.ddcutil.com/). A janela é feita em Python com GTK 4 e libadwaita.

## Recursos

- Brilho, contraste, nitidez e ganho de vermelho, verde e azul
- Controle de temperatura de cor, de quente a frio
- Perfis prontos: Padrão, Noite, Leitura, Frio e Jogo
- Perfis próprios, salvos a partir dos ajustes atuais
- Uso pela janela ou pelo terminal

## Requisitos

- Monitor com DDC/CI ativado no menu dele
- `ddcutil`, Python 3, PyGObject, GTK 4 e libadwaita
- Acesso aos dispositivos `/dev/i2c-*`. Se o `ddcutil detect` só funcionar como root, siga a [documentação de permissões do ddcutil](https://www.ddcutil.com/i2c_permissions/)

No Fedora:

```bash
sudo dnf install ddcutil python3-gobject gtk4 libadwaita
```

## Instalar

```bash
git clone https://github.com/luisciaramicoli/controle-monitor.git
cd controle-monitor
./instalar.sh
```

## Usar pelo terminal

```bash
controle-monitor status
controle-monitor brilho 30
controle-monitor brilho +10
controle-monitor contraste 40
controle-monitor rgb 50 45 40
controle-monitor perfil Noite
controle-monitor notebook 60
```

## Limitações

- Os perfis foram ajustados para o meu monitor Samsung. Outros modelos podem usar escalas diferentes ou não aceitar todos os controles.
- O programa usa o primeiro monitor com DDC/CI que encontrar.
- O brilho do notebook usa `intel_backlight`. Para outra placa de vídeo, altere `BACKLIGHT` no início do arquivo.
