# Forex Signal Intelligence — application Windows

Assistant d’analyse Forex **en lecture seule**, connecté au terminal MetaTrader 5 installé sur le même PC.
Il ne contient aucun appel d’ouverture, modification ou fermeture d’ordre.

## Ce qui est implémenté

- détection/reconnexion MT5 sans demander ni stocker de mot de passe ;
- découverte dynamique des paires Forex et des préfixes/suffixes broker ;
- récupération des ticks, spreads et bougies M1/M5/M15/M30/H1/H4/D1 ;
- contrôles de qualité, fraîcheur et bougies clôturées ;
- EMA 20/50/100/200, RSI, MACD, ADX, ATR, Bollinger et VWAP tick-volume ;
- structure HH/HL/LH/LL, S/R, breakout/retest/fakeout, pin bars, engulfing, rejets ;
- double top/bottom, épaules-tête-épaules, triangles, canaux et drapeaux ;
- BOS, CHoCH/MSS, Order Blocks, FVG, sweeps, liquidité, premium/discount, inducement ;
- scoring de confluence catégorisé sur 100, sans présenter le score comme une probabilité ;
- Entry/SL/TP structurels, tick size/stops level/spread, R/R minimum ;
- déduplication, cooldown, limites d’exposition ;
- pont MQL5 pour dessins préfixés `FSI_` et captures réelles `ChartScreenShot` ;
- suivi virtuel M1, spread BUY/SELL, résultats indéterminés si l’ordre intrabougie est inconnu ;
- SQLite, WAL, snapshots JSON, journaux rotatifs, sauvegardes ;
- backtesting sans look-ahead, coûts, OOS et walk-forward ;
- interface PySide6 avec seulement Positions, Historique et Paramètres ;
- build Windows PyInstaller, dossier portable et installateur Inno Setup.

## Prérequis utilisateur

1. Windows 10/11 x64.
2. MetaTrader 5 x64 installé, ouvert et connecté à un compte (un compte démo est recommandé pour la validation).
3. Trading algorithmique activé dans MT5 pour permettre l’exécution de l’EA graphique.  
   **L’EA ne contient aucune instruction de trading.**

## Broker : JustMarkets

- Serveurs `JustMarkets-Live*` / `JustMarkets-Demo` reconnus automatiquement (affichés par `--diagnostic`).
- Comptes Standard / Pro / Raw / Zero : symboles nus (`EURUSD`). Comptes Standard Cent : suffixe `c` (`EURUSDc`) — géré.
- Heure serveur GMT+2 (GMT+3 en été) : le décalage est calibré sur les ticks réels, jamais supposé.
- Filtre de spread à 25 % de l'ATR M15 (un spread standard de ~1,2 pip sur EURUSD en représente 15–20 %).
- Métaux, cryptos, indices et actions du broker sont exclus par défaut.
- Validez d'abord sur un compte **démo JustMarkets**.

## Installation — paquet portable (ForexSignalIntelligence-Windows-x64.zip)

1. Décompresser le zip dans un dossier permanent, par ex. `C:\ForexSignalIntelligence` (pas dans Téléchargements).
2. Double-cliquer `ForexSignalIntelligence.exe` (SmartScreen : « Informations complémentaires » puis « Exécuter quand même » — l'exe n'est pas signé).
3. Exécuter `Diagnostic.bat` pour contrôler MT5, JustMarkets, les paires et l'EA.
4. `Creer_raccourci_Bureau.bat` crée un raccourci.

Le dossier `runtime` contient Python 3.12 et les bibliothèques ; `app` contient le code. Ne les déplacez pas séparément.
Le paquet est reconstruit par `python packaging/build_portable.py` (Linux ou Windows).

## Installation depuis l’exécutable

1. Lancer `ForexSignalIntelligence-Setup.exe`.
2. Ouvrir MT5 et se connecter au broker.
3. Lancer Forex Signal Intelligence.
4. Ouvrir **Paramètres → Installer / mettre à jour FSI_Bridge dans MT5**.
5. Dans MT5 : `Navigateur → Expert Advisors → ForexSignalIntelligence`.
6. Glisser `FSI_Bridge` sur un graphique et activer **Algo Trading**.
7. Relancer l’application si le terminal venait d’être installé.
8. Vérifier que l’en-tête affiche `MT5 CONNECTÉ` sans avertissement EA.

## Diagnostic

Dans une invite de commandes :

```bat
ForexSignalIntelligence.exe --diagnostic
```

Les contrôles bibliothèque, terminal, compte, paires, bougies, EA et dialogue Python ⇄ EA doivent être `OK`.
« Marché fermé » est normal le week-end.

## Données locales

Dans `Documents\ForexSignalIntelligence` :

```text
Signals\Active\
Signals\Completed\
Screenshots\Before\
Screenshots\After\
Database\fsi.db
Database\Backups\
Logs\fsi.log
settings.json
```

Aucun mot de passe n’est écrit dans ces fichiers.

## Compiler soi-même sous Windows

Installer Python 3.12 x64 et Inno Setup 6, puis :

```bat
build_windows.bat
```

Résultats :

- `dist\ForexSignalIntelligence\ForexSignalIntelligence.exe` (portable) ;
- `dist\installer\ForexSignalIntelligence-Setup.exe` (installateur).

Le workflow `.github/workflows/windows-desktop-build.yml` effectue la même compilation sur un runner Windows et publie l’artefact pendant 30 jours.

## Backtesting

MT5 doit être ouvert et disposer de l’historique demandé :

```bat
ForexSignalIntelligence.exe --backtest --start 2023-01-01 --end 2025-01-01 --symbols EURUSD,GBPUSD,USDJPY
```

Le rapport JSON est enregistré dans le dossier local de l’application et dans SQLite. Le test M1 détaillé est désactivé par défaut pour limiter le volume ; les bougies ambiguës restent « indéterminées » plutôt que d’inventer un résultat.

## Validation indispensable avant usage

Une application de marché ne peut pas être déclarée « parfaite » ou rentable sans validation sur le terminal et le broker cibles.
Après installation :

1. exécuter le diagnostic ;
2. utiliser un compte démo ;
3. contrôler les suffixes symboles et les spreads ;
4. vérifier plusieurs dessins et captures ;
5. lancer un backtest sur les données du broker ;
6. laisser tourner au moins une semaine en démo ;
7. ne jamais interpréter le score comme une probabilité de réussite.

## Limites broker/MT5

- le volume Forex fourni par MT5 est généralement un volume de ticks, pas un volume centralisé ;
- l’historique de spread dépend du broker ;
- si SL et TP sont touchés dans une même bougie M1, le résultat est indéterminé faute de ticks historiques ;
- `ChartScreenShot` exige que MT5 soit ouvert et que l’EA fonctionne ;
- la qualité des données historiques et les horaires sont ceux du broker.

## Statut de validation

- Tests unitaires purs (indicateurs, symboles, risque, SQLite, suivi et métriques) : exécutables sur Linux et Windows.
- Interface PySide6 : test d’instanciation hors écran.
- Connexion, EA, dessins, captures et exécutable : le workflow les compile sous Windows, mais leur validation
  de bout en bout doit obligatoirement être faite sur le PC cible avec le terminal et les données du broker.
  Le diagnostic intégré indique précisément ce qui manque et ne transforme jamais un échec de capture en succès.
