<p align="center"><img src="docs/logo.png" alt="OpenThinRDP" width="480"></p>

<p align="center"><b>Il primo thin client open source con RDP su UDP.<br>
Leggero, gratuito, fatto per Desktop remoto Windows: il desktop resta fluido anche quando la rete non lo è.</b></p>

<p align="center"><i>I tuoi utenti vogliono solo accedere. Il tuo budget vuole solo smettere di perdere soldi.<br>
OpenThinRDP è il thin client gratuito che si configura da solo.</i></p>

<p align="center">
<a href="https://openthinrdp.com/?from=readme-it#download"><b>Scarica</b></a> (il gestore o l'Assistant scrivono la chiavetta per te)
&nbsp;·&nbsp; <a href="https://openthinrdp.com/?from=readme-it">Sito</a>
&nbsp;·&nbsp; <a href="https://openthinrdp.com/manager.html?from=readme-it">Il gestore</a>
&nbsp;·&nbsp; <a href="README.md">English</a>
</p>

<p align="center"><sub>Versione attuale (current release): <a href="https://github.com/OpenThinRdp/openthinrdp/releases/tag/v0.5.1">OpenThinRDP 0.5.1</a> (2026-12-31) e <a href="https://github.com/OpenThinRdp/openthinrdp-manager/releases/tag/v1.3.4">OpenThinRDP Manager 1.3.4</a> &nbsp;·&nbsp; <a href="CHANGELOG.md">Cosa è cambiato</a></sub></p>

<p align="center"><a href="https://scorecard.dev/viewer/?uri=github.com/OpenThinRdp/openthinrdp"><img src="https://api.scorecard.dev/projects/github.com/OpenThinRdp/openthinrdp/badge" alt="OpenSSF Scorecard"></a></p>

Questa pagina riassume il progetto in italiano. La documentazione completa e aggiornata è in inglese: i link qui sotto
portano lì.

## OpenThinRDP: il thin client

OpenThinRDP è un sistema leggero che fa una cosa sola e la fa bene: si accende in pochi secondi sul modulo di accesso
e apre il tuo Windows a tutto schermo, il desktop o la VM dell'utente tramite un RD Connection Broker, un host di
sessione o qualsiasi PC con Desktop remoto, in sede o nel cloud.

- **RDP su UDP acceso dal primo avvio**: con metà dei pacchetti persi il desktop va ancora a 19-21 fotogrammi al
  secondo, dove il TCP è fermo. Le correzioni nate dai nostri test sono entrate in FreeRDP
  ([#13608](https://github.com/FreeRDP/FreeRDP/pull/13608)). [I numeri misurati](docs/udp.md).
- **Webcam fino a 1080p a 30 fps** in Teams e Zoom, con l'accelerazione hardware dove la postazione la offre; cuffie,
  chiavette di firma e strumenti USB come se fossero collegati a Windows.
- **Debian 13**, da 2 GB di RAM su qualsiasi PC o thin client a 64 bit, installato o live da una chiavetta USB. Hyper-V, Proxmox, VMware o cloud: va
  bene qualsiasi infrastruttura con Desktop remoto Windows.
- **Gestione da una cartella condivisa**: configurazione centrale, aggiornamenti firmati, logo, lo schermo di ogni
  postazione nel browser. Nessun agente, nessun server di gestione, nessuna licenza per postazione.
- **Configurazione automatica dal dominio** (zero-touch), VPN, 802.1X, RD Gateway.
- Licenza GPLv3. Alternativa gratuita a IGEL OS e Dell ThinOS: [il confronto](docs/alternatives.md).

Per iniziare: [Getting started](docs/guides/getting-started.md) · [Hardware provato](docs/hardware.md) ·
[FAQ](docs/faq.md) · [Novità di ogni versione](CHANGELOG.md).

## OpenThinRDP Manager: il gestore

Il gestore **non è uno script PowerShell per modificare i file .conf**: è un programma Windows gratuito, con
l'interfaccia in italiano, inglese, tedesco, spagnolo, francese, olandese e cinese, che non si
installa. Fa due cose in una finestra:

- **Centro salute dell'infrastruttura Windows**, anche senza nessun thin client OpenThinRDP: host e cluster di failover
  Hyper-V, Servizi Desktop remoto, controller di dominio e DNS, SQL Server AlwaysOn, backup delle VM, Dell iDRAC,
  Proxmox, vSphere, Veeam, Citrix e certificati. Trova cosa non va, lo dice in una frase e lo ripara quando confermi.
  Nessun agente, nessun server, nessun database.
- **Gestione della flotta OpenThinRDP**: stato di ogni postazione, impostazioni centrali, gruppi, aggiornamenti,
  sessioni e desktop, schermo remoto.

Si aggiorna da solo dalle release firmate. Pagina del gestore: [openthinrdp.com/manager.html](https://openthinrdp.com/manager.html?from=readme-it) ·
progetto: [OpenThinRdp/openthinrdp-manager](https://github.com/OpenThinRdp/openthinrdp-manager) ·
guida: [docs/manager.md](docs/manager.md).

## Domande rapide

**OpenThinRDP è gratuito?** Sì: il sistema dei thin client è open source (GPLv3), il gestore è gratuito anche per uso
commerciale.

**Serve un server di gestione?** No: basta una cartella condivisa di Windows; il gestore lavora su quella.

**Il gestore funziona senza thin client OpenThinRDP?** Sì: il centro salute controlla Hyper-V, Desktop remoto, dominio,
SQL, backup e hardware anche da solo.

**Dove segnalo un problema?** Nelle [issue di GitHub](https://github.com/OpenThinRdp/openthinrdp/issues), in italiano o in
inglese.

## Sostieni il progetto

OpenThinRDP è gratuito e resta gratuito. Se ti fa risparmiare licenze, una donazione lo aiuta a crescere: compra thin
client usati per provare altri modelli e paga le macchine di build e di test.

- [Sostienilo su Liberapay](https://liberapay.com/Ceschi-Ops), una volta o ogni mese
- [Dona con PayPal](https://paypal.me/openthinrdp)
