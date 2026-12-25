# Vie privée

OptiPC n'a ni compte, ni publicité, ni statistiques. Ses auteurs ne reçoivent aucune donnée.

## Ce qui reste sur le PC
L'historique, les préférences et la dernière analyse sont dans `%APPDATA%\OptiPC`, ou dans le dossier d'OptiPC pour la version portable. La désinstallation propose de les effacer.

## Ce qui passe par Internet
Comme pour tout site, le serveur contacté voit l'adresse IP du PC. OptiPC n'y ajoute aucune information personnelle.

| Quand | Vers qui | Pourquoi |
|---|---|---|
| À l'ouverture, au plus toutes les 30 minutes si tout est à jour | Windows Update et `aka.ms` (Microsoft) | Savoir si Windows et Visual C++ sont à jour |
| Si vous mettez Visual C++ à jour | `aka.ms` (Microsoft) | Télécharger le programme officiel |
| Si vous testez la connexion | Votre box, `1.1.1.1` (Cloudflare), `msftconnecttest.com` (Microsoft) | Mesurer le réseau |
| Si vous activez la barre des tâches XP sans avoir RetroBar | Catalogue winget de Microsoft et GitHub | Télécharger RetroBar, après votre accord |
| Si vous cliquez sur un lien | Le site affiché, dans votre navigateur | Pages d'AMD, Intel, NVIDIA ou RetroBar |

La fenêtre d'OptiPC utilise Microsoft Edge WebView2, un composant de Windows soumis à la [déclaration de confidentialité de Microsoft](https://privacy.microsoft.com/privacystatement).

## In English
OptiPC has no account, no ads and no telemetry. Its authors receive no data. History and preferences stay on the PC.

Network access is limited to:
- **When the app opens** (at most every 30 minutes once everything is up to date): Windows Update and `aka.ms` (Microsoft), to check whether Windows and Visual C++ are up to date.
- **Only when the user asks**: downloading the official Visual C++ installer from Microsoft, downloading RetroBar through Microsoft's winget (only for the optional XP taskbar), a connection test (router, `1.1.1.1`, `msftconnecttest.com`), and links opened in the browser.

No personal information is added to these requests. The window uses Microsoft Edge WebView2, covered by the [Microsoft Privacy Statement](https://privacy.microsoft.com/privacystatement).
