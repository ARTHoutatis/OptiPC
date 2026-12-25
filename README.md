# OptiPC

Une application Windows 11, gratuite et en français, qui aide un PC lent à retrouver de la place et de la réactivité. Pas besoin de s'y connaître.

![La page d'accueil d'OptiPC](images/accueil.png)

## Ce qu'elle fait
- **Nettoyage** : supprime les fichiers temporaires et les caches. La corbeille et les téléchargements demandent toujours une confirmation.
- **Applis** : montre ce qui se lance au démarrage et ce qui ralentit le PC.
- **Mises à jour** : dit si Windows et Visual C++ sont à jour.
- **Options** : des réglages expliqués en une phrase, chacun avec son interrupteur.
- **Erreurs à éviter** : signale les « astuces » qui abîment un PC, et aide à revenir en arrière.
- **Style Windows** : un style façon Windows XP, facultatif.

OptiPC ne désactive jamais l'antivirus, le pare-feu ni Windows Update.

## Installer
1. Téléchargez `OptiPC-Installation.exe` depuis la page [Releases](../../releases).
2. Ouvrez-le et suivez les étapes. Une version portable, pour clé USB, est proposée.

Il faut Windows 11 en 64 bits et Microsoft Edge WebView2, déjà présent sur la plupart des PC.

## Ce qui est modifié sur le PC
Rien ne change sans votre clic. Les réglages qui touchent tout le PC passent en plus par la demande d'accord de Windows. Chaque action est notée dans l'historique.

Pour désinstaller : Paramètres de Windows → Applications → OptiPC. Les réglages déjà appliqués à Windows restent en place : désactivez-les avant dans OptiPC si vous voulez revenir en arrière.

## Vie privée
Pas de compte, pas de publicité, pas de statistiques. Le détail est dans [CONFIDENTIALITE.md](CONFIDENTIALITE.md).

## Pour les curieux
| Dossier | Contenu |
|---|---|
| `app/main.pyw` | le démarrage |
| `app/catalog.json` | la liste des nettoyages et des réglages, avec leurs textes |
| `app/optipc/` | le moteur, en Python |
| `app/renderer/` | l'interface : HTML, CSS, JavaScript |
| `app/resources/` | les scripts PowerShell et les images |
| `construction/` | de quoi refaire l'installateur |

Refaire l'installateur, avec Python 3 et [NSIS](https://nsis.sourceforge.io) :

```
pip install -r construction/outils.txt
python construction/construire.py
```

Un problème, une idée ? Ouvrez une [Issue](../../issues).

## Licence
[MIT](LICENSE). Les composants fournis par d'autres sont listés dans [LICENCES-TIERCES.md](LICENCES-TIERCES.md).

---

## In English
OptiPC is a free Windows 11 app (French interface) that cleans temporary files, shows what slows a PC down and explains a few safe settings in plain words. Nothing is changed without a click, system-wide changes go through UAC, and the app never disables Defender, the firewall or Windows Update. It can be removed from Windows Settings.

### Code signing policy
Releases are **not signed yet**. We plan to apply to the [SignPath Foundation](https://signpath.org) programme for open source projects.

- Committers and reviewers: [@ARTHoutatis](https://github.com/ARTHoutatis)
- Approvers: [@ARTHoutatis](https://github.com/ARTHoutatis)
- Privacy policy: [CONFIDENTIALITE.md](CONFIDENTIALITE.md#in-english)

Every release is built by [GitHub Actions](.github/workflows/construire.yml) from the tagged source. Third-party downloads are pinned by SHA-256.
