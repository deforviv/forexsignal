import { useEffect, useState, type ReactNode } from "react";

type IconName =
  | "activity"
  | "archive"
  | "arrow"
  | "check"
  | "chevron"
  | "clock"
  | "close"
  | "database"
  | "history"
  | "info"
  | "link"
  | "pulse"
  | "refresh"
  | "search"
  | "settings"
  | "shield"
  | "sliders"
  | "terminal";

function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  const paths: Record<IconName, ReactNode> = {
    activity: <path d="M3 12h4l2.2-6 4.2 12L16 12h5" />,
    archive: (
      <>
        <path d="M4 7h16v13H4z" />
        <path d="M3 3h18v4H3zm6 8h6" />
      </>
    ),
    arrow: (
      <>
        <path d="m5 12 7-7 7 7" />
        <path d="M12 5v14" />
      </>
    ),
    check: <path d="m5 12 4 4L19 6" />,
    chevron: <path d="m9 18 6-6-6-6" />,
    clock: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 7v5l3 2" />
      </>
    ),
    close: <path d="m6 6 12 12M18 6 6 18" />,
    database: (
      <>
        <ellipse cx="12" cy="5" rx="8" ry="3" />
        <path d="M4 5v7c0 1.7 3.6 3 8 3s8-1.3 8-3V5" />
        <path d="M4 12v7c0 1.7 3.6 3 8 3s8-1.3 8-3v-7" />
      </>
    ),
    history: (
      <>
        <path d="M3 12a9 9 0 1 0 3-6.7L3 8" />
        <path d="M3 3v5h5m4-1v5l3 2" />
      </>
    ),
    info: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 11v5m0-8h.01" />
      </>
    ),
    link: (
      <>
        <path d="m10 13 4-4" />
        <path d="M7.5 16.5 5 19a4 4 0 0 1-6-6l3-3a4 4 0 0 1 5.6-.4" transform="translate(4 -1)" />
        <path d="M16.5 7.5 19 5a4 4 0 0 0-6-6l-3 3a4 4 0 0 0-.4 5.6" transform="translate(-1 4)" />
      </>
    ),
    pulse: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M7 12h3l1.5-4 2 8 1.5-4h2" />
      </>
    ),
    refresh: (
      <>
        <path d="M20 7V3l-2.1 2.1A8 8 0 1 0 20 13" />
        <path d="M20 3h-4" />
      </>
    ),
    search: (
      <>
        <circle cx="11" cy="11" r="7" />
        <path d="m20 20-4-4" />
      </>
    ),
    settings: (
      <>
        <circle cx="12" cy="12" r="3" />
        <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-2.8 2.8-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6v.2h-4V21a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1L4.2 17l.1-.1a1.7 1.7 0 0 0 .3-1.9A1.7 1.7 0 0 0 3 14H2.8v-4H3a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L4.2 7 7 4.2l.1.1A1.7 1.7 0 0 0 9 4.6a1.7 1.7 0 0 0 1-1.6v-.2h4V3a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l.1-.1L19.8 7l-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.6 1h.2v4H21a1.7 1.7 0 0 0-1.6 1Z" />
      </>
    ),
    shield: (
      <>
        <path d="M12 22s8-3.5 8-10V5l-8-3-8 3v7c0 6.5 8 10 8 10Z" />
        <path d="m9 12 2 2 4-5" />
      </>
    ),
    sliders: (
      <>
        <path d="M4 6h5m4 0h7M4 12h9m4 0h3M4 18h3m4 0h9" />
        <circle cx="11" cy="6" r="2" />
        <circle cx="15" cy="12" r="2" />
        <circle cx="9" cy="18" r="2" />
      </>
    ),
    terminal: (
      <>
        <rect x="3" y="4" width="18" height="16" rx="2" />
        <path d="m7 9 3 3-3 3m6 0h4" />
      </>
    ),
  };

  return (
    <svg
      aria-hidden="true"
      fill="none"
      height={size}
      viewBox="0 0 24 24"
      width={size}
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth="1.7"
    >
      {paths[name]}
    </svg>
  );
}

function Wordmark() {
  return (
    <div className="flex items-center gap-3">
      <div className="brand-mark" aria-hidden="true">
        <span />
        <span />
        <span />
      </div>
      <div>
        <div className="text-[13px] font-semibold tracking-[0.15em] text-white">FOREX SIGNAL</div>
        <div className="text-[9px] font-medium tracking-[0.29em] text-cyan-300">INTELLIGENCE</div>
      </div>
    </div>
  );
}

function StatusPill() {
  return (
    <div className="status-pill">
      <span className="status-dot" />
      MT5 NON CONNECTÉ
    </div>
  );
}

function SettingsPanel({ onClose }: { onClose: () => void }) {
  const [threshold, setThreshold] = useState(85);
  const [screenshots, setScreenshots] = useState(true);

  useEffect(() => {
    const saved = window.localStorage.getItem("fsi-threshold");
    if (saved) setThreshold(Number(saved));
  }, []);

  return (
    <div className="modal-layer" role="presentation" onMouseDown={onClose}>
      <aside
        aria-label="Paramètres"
        className="settings-panel"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="flex items-start justify-between">
          <div>
            <p className="eyebrow">CONFIGURATION</p>
            <h2 className="mt-2 text-xl font-semibold tracking-tight text-white">Paramètres</h2>
          </div>
          <button className="icon-button" aria-label="Fermer" onClick={onClose}>
            <Icon name="close" />
          </button>
        </div>

        <div className="mt-9 space-y-3">
          <div className="setting-block">
            <div className="flex items-center gap-3">
              <div className="setting-icon"><Icon name="terminal" /></div>
              <div>
                <p className="text-sm font-medium text-white">Connexion MetaTrader 5</p>
                <p className="mt-1 text-xs text-slate-500">Aucun terminal détecté dans cet environnement</p>
              </div>
            </div>
            <button className="secondary-button mt-4 w-full" disabled>
              <Icon name="refresh" size={15} />
              Rechercher un terminal
            </button>
          </div>

          <div className="setting-block">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-white">Seuil de publication</p>
                <p className="mt-1 text-xs text-slate-500">Score technique minimum</p>
              </div>
              <span className="score-value">{threshold}/100</span>
            </div>
            <input
              aria-label="Seuil de publication"
              className="range"
              max="95"
              min="75"
              onChange={(event) => {
                const value = Number(event.target.value);
                setThreshold(value);
                window.localStorage.setItem("fsi-threshold", String(value));
              }}
              type="range"
              value={threshold}
            />
            <div className="mt-2 flex justify-between text-[10px] text-slate-600">
              <span>75</span><span>Haute qualité</span><span>95</span>
            </div>
          </div>

          <div className="setting-block flex items-center justify-between">
            <div>
              <p className="text-sm font-medium text-white">Captures MT5</p>
              <p className="mt-1 text-xs text-slate-500">Avant et après chaque signal</p>
            </div>
            <button
              aria-label="Activer les captures"
              aria-pressed={screenshots}
              className={`toggle ${screenshots ? "toggle-on" : ""}`}
              onClick={() => setScreenshots(!screenshots)}
            >
              <span />
            </button>
          </div>
        </div>

        <div className="security-note">
          <Icon name="shield" size={17} />
          <p>Lecture seule. L'application n'ouvre, ne modifie et ne ferme aucune position.</p>
        </div>
      </aside>
    </div>
  );
}

function EmptyPositions() {
  return (
    <section className="empty-card">
      <div className="radar-wrap" aria-hidden="true">
        <div className="radar-ring radar-ring-one" />
        <div className="radar-ring radar-ring-two" />
        <div className="radar-ring radar-ring-three" />
        <div className="radar-cross radar-horizontal" />
        <div className="radar-cross radar-vertical" />
        <div className="radar-sweep" />
        <div className="radar-center"><Icon name="pulse" size={19} /></div>
      </div>
      <h2 className="mt-8 text-lg font-semibold tracking-tight text-white">En attente de connexion</h2>
      <p className="mt-2 max-w-md text-center text-sm leading-6 text-slate-500">
        Ouvrez MetaTrader 5 sur votre ordinateur pour démarrer l'analyse automatique des marchés Forex.
      </p>
      <button className="primary-button mt-7" disabled>
        <Icon name="link" size={16} />
        Connecter MetaTrader 5
      </button>
      <div className="mt-5 flex items-center gap-2 text-[11px] text-slate-600">
        <Icon name="info" size={13} />
        Connexion locale sécurisée, sans identifiants requis
      </div>
    </section>
  );
}

function HistoryEmpty() {
  return (
    <section className="empty-card">
      <div className="empty-icon"><Icon name="archive" size={25} /></div>
      <h2 className="mt-6 text-lg font-semibold tracking-tight text-white">Aucun signal archivé</h2>
      <p className="mt-2 max-w-sm text-center text-sm leading-6 text-slate-500">
        Les signaux terminés apparaîtront ici avec leurs captures avant et après, leur résultat et leur durée.
      </p>
    </section>
  );
}

export default function App() {
  const [view, setView] = useState<"positions" | "history">("positions");
  const [settingsOpen, setSettingsOpen] = useState(false);

  return (
    <div className="app-shell">
      <header className="topbar">
        <Wordmark />
        <div className="flex items-center gap-3">
          <StatusPill />
          <button
            aria-label="Ouvrir les paramètres"
            className="icon-button"
            onClick={() => setSettingsOpen(true)}
          >
            <Icon name="settings" size={19} />
          </button>
        </div>
      </header>

      <div className="workspace">
        <aside className="sidebar">
          <nav aria-label="Navigation principale" className="space-y-1.5">
            <button
              className={`nav-item ${view === "positions" ? "nav-active" : ""}`}
              onClick={() => setView("positions")}
            >
              <Icon name="activity" />
              <span>Positions</span>
              <span className="nav-count">0</span>
            </button>
            <button
              className={`nav-item ${view === "history" ? "nav-active" : ""}`}
              onClick={() => setView("history")}
            >
              <Icon name="history" />
              <span>Historique</span>
            </button>
          </nav>

          <div className="sidebar-bottom">
            <div className="system-row">
              <span className="system-icon"><Icon name="database" size={14} /></span>
              <div>
                <p>Base locale</p>
                <span>En attente</span>
              </div>
            </div>
            <div className="system-row">
              <span className="system-icon"><Icon name="clock" size={14} /></span>
              <div>
                <p>Prochaine analyse</p>
                <span>Après connexion</span>
              </div>
            </div>
            <p className="mt-6 text-[9px] tracking-[0.14em] text-slate-700">VERSION INTERFACE 0.1.0</p>
          </div>
        </aside>

        <main className="content">
          <div className="content-heading">
            <div>
              <p className="eyebrow">{view === "positions" ? "SIGNAL DESK" : "ARCHIVES"}</p>
              <h1>{view === "positions" ? "Positions" : "Historique"}</h1>
              <p>
                {view === "positions"
                  ? "Opportunités validées par le moteur de confluence."
                  : "Suivi complet des signaux terminés."}
              </p>
            </div>
            <div className="analysis-state">
              <span><Icon name="search" size={14} /></span>
              <div>
                <p>Analyse suspendue</p>
                <small>Terminal MT5 requis</small>
              </div>
            </div>
          </div>

          <div className="summary-strip">
            <div>
              <span>Positions actives</span>
              <strong>0</strong>
            </div>
            <i />
            <div>
              <span>En attente</span>
              <strong>0</strong>
            </div>
            <i />
            <div>
              <span>Dernier cycle</span>
              <strong className="muted-value">—</strong>
            </div>
            <i />
            <div>
              <span>Seuil minimum</span>
              <strong className="cyan-value">85</strong><em>/100</em>
            </div>
          </div>

          {view === "positions" ? <EmptyPositions /> : <HistoryEmpty />}
        </main>
      </div>

      {settingsOpen && <SettingsPanel onClose={() => setSettingsOpen(false)} />}
    </div>
  );
}
