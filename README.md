# Forex Signal Intelligence

Assistant d'analyse Forex pour Windows, connecté à **MetaTrader 5** (testé pour le broker **JustMarkets**).
Il analyse, propose des signaux (Entry / SL / TP), dessine sur les graphiques MT5, prend des captures réelles et suit les signaux.
**Il n'ouvre, ne modifie ni ne ferme jamais aucune position.** Le score est une qualité de confluence technique, pas une probabilité de gain.

- `desktop/` — application Windows (Python, PySide6), Expert Advisor MQL5, tests, packaging. Voir `desktop/README.md`.
- `src/` — maquette web de l'interface (React/Vite), non utilisée par l'application Windows.

## Installation sur votre ordinateur (Windows 10/11 x64)

### Option A — la plus simple : paquet portable
1. Sur GitHub : onglet **Releases** (ou **Actions → Build Windows Desktop → dernier run → Artifacts**) → téléchargez `ForexSignalIntelligence-Windows-x64.zip`.
2. Décompressez dans un dossier permanent, par ex. `C:\ForexSignalIntelligence` (pas dans Téléchargements, pas dans Program Files).
3. Installez [MetaTrader 5 de JustMarkets](https://justmarkets.com), connectez-vous (compte **démo** pour commencer) et laissez MT5 ouvert.
4. Double-cliquez `Diagnostic.bat` : chaque ligne doit être `[OK]` (« marché ouvert » peut échouer le week-end ; « EA » échouera tant que l'étape 6 n'est pas faite).
5. Double-cliquez `ForexSignalIntelligence.exe`. Si SmartScreen s'affiche : **Informations complémentaires → Exécuter quand même** (l'exe n'est pas signé).
6. Dans l'application : icône ⚙ → **Installer / mettre à jour FSI_Bridge dans MT5**. Puis dans MT5 : *Navigateur → Expert Advisors → ForexSignalIntelligence → FSI_Bridge* → glisser sur un graphique, et activer **Algo Trading** (l'EA ne contient aucune instruction de trading).
7. Relancez `Diagnostic.bat` : tout doit être `[OK]`. L'en-tête de l'application affiche alors `MT5 CONNECTÉ`.
8. (Optionnel) `Creer_raccourci_Bureau.bat` crée un raccourci.

### Option B — installateur
Le workflow produit aussi `ForexSignalIntelligence-Setup.exe` (artefact *ForexSignalIntelligence-Windows-x64*). Lancez-le et suivez l'assistant, puis reprenez à l'étape 3 ci-dessus.

### Option C — compiler soi-même
Voir `desktop/README.md` (`desktop\build_windows.bat`).

## Fonctionnement en continu (v1.1)
- Plus d'attente de 5 minutes : le moteur enchaîne les analyses (pause de 3 s) et **publie un signal dès que les analyses le valident**. Les confirmations restent basées sur des bougies clôturées.
- Seuil de publication par défaut : **75/100** (réglable de 65 à 95 dans ⚙). L'en-tête affiche la *meilleure confluence* du moment pour voir que l'analyse tourne même sans signal.
- Les tracés MT5 sont envoyés pour **chaque** signal, même si les captures sont désactivées. Le bouton **⚙ → Tester les tracés sur MT5** dessine une zone/SL/TP de TEST sur EURUSD M15 pour vérifier l'EA sans attendre un signal.
- À la première connexion, l'EA `FSI_Bridge` est copié et compilé automatiquement dans MT5. Il reste à le **glisser une fois sur un graphique** et à activer *Algo Trading*.

## Si « Tester les tracés sur MT5 » échoue (v1.2)
Le message indique la cause exacte :
- **EA inactif** : glissez `FSI_Bridge` sur un graphique MT5 et activez *Algo Trading*.
- **Version EA obsolète / « ne lit pas les commandes »** : ⚙ → *Installer / mettre à jour FSI_Bridge*, puis dans MT5 **retirez FSI_Bridge du graphique** (clic droit → Expert Advisors → Supprimer) et **rattachez-le**. Si la compilation automatique échoue : MT5 → F4 (MetaEditor) → ouvrir `FSI_Bridge.mq5` → F7.
- **« a lu la commande mais n'a pas répondu »** : ouvrez l'onglet *Experts* de MT5 et lisez les lignes `FSI_Bridge:`.
Le bouton ⚙ → *Copier le rapport de diagnostic* fournit l'état complet (MT5, EA, motifs de rejet des signaux, erreurs).

## Où sont mes données ?
`Documents\ForexSignalIntelligence\` : `Database\fsi.db` (+ sauvegardes), `Screenshots\Before|After`, `Signals\Active|Completed`, `Logs\fsi.log`, `settings.json`.

## En cas de problème
| Symptôme | Cause probable | Solution |
|---|---|---|
| `MT5 NON CONNECTÉ` | MT5 fermé ou non connecté au broker | Ouvrir MT5, vérifier l'indicateur de connexion en bas à droite |
| `MT5 CONNECTÉ — EA ABSENT` | FSI_Bridge non attaché | Étape 6 + bouton *Tester les tracés* ; vérifier le bouton Algo Trading et l'onglet *Experts* de MT5 |
| Aucun signal | Normal : peu de signaux voulus (seuil 75/100) | Surveiller « Meilleure confluence » ; baisser le seuil dans ⚙ si besoin ; le week-end le marché est fermé |
| Écran blanc / erreur au démarrage | Visual C++ Redistributable absent | Installer *VC++ Redistributable 2015-2022 x64* |
| Captures échouées | EA inactif ou graphique non chargé | `Diagnostic.bat`, puis bouton « Réessayer la capture » dans la fiche |

Journal détaillé : `Documents\ForexSignalIntelligence\Logs\fsi.log` et `diagnostic.txt`.
