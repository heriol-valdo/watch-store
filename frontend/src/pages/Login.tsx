import { createSignal, For, Show } from "solid-js";
import { login } from "../lib/auth";

// Comptes créés par seed-auth (mot de passe : DEMO_PASSWORD du .env) ; le clic ne remplit que l'e-mail
const DEMO = [
  { email: "admin@watchstore.local", role: "Admin", what: "tout voir, comptes et plateforme" },
  { email: "analyst@watchstore.local", role: "Analyste", what: "ventes, commandes, indicateurs" },
  { email: "logistics@watchstore.local", role: "Logistique", what: "stocks et entrepôts" },
  { email: "catalog_manager@watchstore.local", role: "Catalogue", what: "fiches produit et prix" },
];
const FEATURES = [
  { title: "Ventes en temps réel", text: "Chiffre d'affaires, commandes et panier moyen recalculés par Flink à chaque minute." },
  { title: "Alertes sonores", text: "Rupture de stock, pics de refus de paiement, entrepôts saturés : vous êtes prévenu à l'instant." },
  { title: "Toute la chaîne visible", text: "De l'API au data lake : Debezium, Kafka, Flink et les jobs de nuit, en direct." },
];
const REMEMBER = "watchstore.email";
const remembered = () => { try { return localStorage.getItem(REMEMBER) ?? ""; } catch { return ""; } };

export default function Login() {
  const [email, setEmail] = createSignal(remembered());
  const [password, setPassword] = createSignal("");
  const [show, setShow] = createSignal(false);
  const [caps, setCaps] = createSignal(false);
  const [busy, setBusy] = createSignal(false);
  const [error, setError] = createSignal<string | null>(null);
  let pwd!: HTMLInputElement;

  async function submit(e: SubmitEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    const err = await login(email().trim(), password()).catch(() => "Service d'authentification injoignable, réessayez dans un instant");
    setBusy(false);
    if (err) { setError(err); setPassword(""); pwd.focus(); return; }
    try { localStorage.setItem(REMEMBER, email().trim()); } catch { /* confort seulement */ }
  }

  return (
    <div class="auth">
      <section class="auth-intro" aria-label="WatchStore Ops">
        <span class="brand">WATCHSTORE<i>//</i>OPS</span>
        <div class="auth-pitch">
          <span class="live">PLATEFORME EN DIRECT</span>
          <h1>La console d'exploitation de la boutique.</h1>
          <p>Un seul endroit pour suivre les ventes, les stocks, les alertes et toute la chaîne de données, selon votre rôle.</p>
        </div>
        <svg class="auth-flow" viewBox="0 0 520 64" role="img" aria-label="Chaîne de données : API, Debezium, Kafka, Flink, console">
          <For each={["API", "Debezium", "Kafka", "Flink", "Console"]}>{(n, i) => <>
            <rect x={i() * 106} y="14" width="92" height="36" rx="8" class={i() === 4 ? "hot" : ""} />
            <text x={i() * 106 + 46} y="37" text-anchor="middle">{n}</text>
            <Show when={i() < 4}><line x1={i() * 106 + 92} y1="32" x2={i() * 106 + 106} y2="32" /></Show>
          </>}</For>
        </svg>
        <ul class="auth-features">
          <For each={FEATURES}>{(f) => <li><b>{f.title}</b><span>{f.text}</span></li>}</For>
        </ul>
        <small class="auth-foot">Environnement de démonstration · données générées · {location.host}</small>
      </section>

      <section class="auth-form">
        <form class="login" onSubmit={submit}>
          <div class="login-head">
            <h2>Connexion</h2>
            <p>Utilisez votre compte WatchStore.</p>
          </div>
          <label for="email">E-mail</label>
          <input id="email" type="email" autocomplete="username" placeholder="prenom.nom@watchstore.local" required
            value={email()} onInput={(e) => setEmail(e.currentTarget.value)} />
          <label for="password">Mot de passe</label>
          <div class="pwd-field">
            <input id="password" ref={pwd} type={show() ? "text" : "password"} autocomplete="current-password" required
              value={password()} onInput={(e) => setPassword(e.currentTarget.value)}
              onKeyUp={(e) => setCaps(e.getModifierState("CapsLock"))} aria-describedby="caps" />
            <button type="button" class="reveal" onClick={() => setShow(!show())} aria-label={show() ? "Masquer le mot de passe" : "Afficher le mot de passe"} aria-pressed={show()}>
              {show() ? "Masquer" : "Afficher"}
            </button>
          </div>
          <Show when={caps()}><p id="caps" class="hint warn-text">Majuscules verrouillées</p></Show>
          <Show when={error()}><p class="error" role="alert">{error()}</p></Show>
          <button type="submit" class="submit" disabled={busy()}>{busy() ? "Connexion…" : "Se connecter →"}</button>

          <div class="demo-accounts">
            <span class="label">Comptes de démonstration</span>
            <For each={DEMO}>{(d) =>
              <button type="button" class={`demo ${email() === d.email ? "on" : ""}`} onClick={() => { setEmail(d.email); setError(null); pwd.focus(); }}>
                <b>{d.role}</b><small>{d.what}</small>
              </button>}</For>
            <p class="hint">Mot de passe : <code>DEMO_PASSWORD</code> du fichier <code>.env</code>.</p>
          </div>
        </form>
      </section>
    </div>
  );
}
