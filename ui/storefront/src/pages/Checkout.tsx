/*
 * Page de paiement (route /commande) : coordonnées, carte, récapitulatif, puis POST /api/checkout.
 * Entrées : panier (store.ts), compte éventuel (pré-remplit et verrouille l'e-mail), GET /api/config (mode de paiement).
 * Paiement : simulation (numéro vérifié par Luhn, seuls card_last4 et card_fingerprint SHA-256 partent) ou Stripe en
 *   mode test (iframe Stripe Elements, createPaymentMethod -> stripe_payment_method pm_...) ; voir payment.ts.
 * Idempotence : checkout_id = UUID gardé en sessionStorage (watchstore.checkout_id) ; un double clic, un rechargement
 *   ou une panne réseau rejoue la MÊME clé (shop -> Orders Idempotency-Key web-<checkout_id>) : jamais deux débits.
 *   La clé est oubliée après un succès ou une réponse définitive (402, 403, 409, 422).
 * Option « créer un compte » : POST /api/account/register avant la commande (EMAIL_TAKEN ignoré).
 * Sortie : panier vidé, navigation vers /confirmation/<order_ref>?email=... ; sinon message d'erreur de shop affiché.
 */
import { A, useNavigate } from "@solidjs/router";
import { createEffect, createResource, createSignal, For, onCleanup, Show } from "solid-js";
import { api, ApiError } from "../api";
import { euros } from "../format";
import { I, Icon } from "../icons";
import { digits, expiryOk, fingerprint, formatCard, formatExpiry, loadStripe, luhn } from "../payment";
import { store } from "../store";
import { WatchVisual } from "../WatchArt";

const COUNTRIES = [["FR", "France"], ["BE", "Belgique"], ["CH", "Suisse"], ["LU", "Luxembourg"], ["DE", "Allemagne"], ["ES", "Espagne"], ["IT", "Italie"]] as const;
const ATTEMPT = "watchstore.checkout_id";

/** Une clé par tentative de paiement : un double clic ou un rechargement rejoue la même commande, sans second débit. */
const attemptId = () => {
  try { const v = sessionStorage.getItem(ATTEMPT); if (v) return v; } catch { /* navigation privée */ }
  const id = crypto.randomUUID();
  try { sessionStorage.setItem(ATTEMPT, id); } catch { /* idem */ }
  return id;
};
const newAttempt = () => { try { sessionStorage.removeItem(ATTEMPT); } catch { /* idem */ } };

export default function Checkout() {
  const navigate = useNavigate();
  const [cfg] = createResource(() => api.config().catch(() => ({ stripe_publishable_key: null, payment_provider: "simulation" as const })));
  const acc = () => store.account();
  const [email, setEmail] = createSignal("");
  const [first, setFirst] = createSignal(""); const [last, setLast] = createSignal("");
  const [country, setCountry] = createSignal("FR"); const [phone, setPhone] = createSignal("");
  const [createAcc, setCreateAcc] = createSignal(false); const [pwd, setPwd] = createSignal("");
  const [card, setCard] = createSignal(""); const [exp, setExp] = createSignal(""); const [cvc, setCvc] = createSignal(""); const [holder, setHolder] = createSignal("");
  const [busy, setBusy] = createSignal(false);
  const [error, setError] = createSignal<string | null>(null);
  const [touched, setTouched] = createSignal(false);
  createEffect(() => { const a = acc(); if (a) { setEmail(a.email); setFirst(a.first_name); setLast(a.last_name); } });

  // Stripe : champ carte sécurisé (iframe), seulement si une clé de test est configurée
  let stripeBox!: HTMLDivElement;
  let stripe: Awaited<ReturnType<typeof loadStripe>> | null = null;
  let stripeCard: { destroy: () => void } | null = null;
  const [stripeErr, setStripeErr] = createSignal<string | null>(null);
  createEffect(async () => {
    const key = cfg()?.stripe_publishable_key;
    if (!key || stripeCard) return;
    try {
      stripe = await loadStripe(key);
      const el = stripe.elements({ locale: "fr" }).create("card", { hidePostalCode: true, style: { base: { fontFamily: "DM Sans, sans-serif", fontSize: "16px", color: "#111" } } });
      el.mount(stripeBox);
      el.on("change", (e) => setStripeErr(e.error?.message ?? null));
      stripeCard = el as never;
      (stripeBox as any).__card = el;
    } catch (e) { setStripeErr((e as Error).message); }
  });
  onCleanup(() => stripeCard?.destroy());
  const useStripe = () => !!cfg()?.stripe_publishable_key;

  const problems = () => {
    const p: Record<string, string> = {};
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email().trim())) p.email = "Adresse e-mail invalide";
    if (!first().trim()) p.first = "Prénom requis";
    if (!last().trim()) p.last = "Nom requis";
    if (createAcc() && !acc() && pwd().length < 10) p.pwd = "10 caractères minimum";
    if (!useStripe()) {
      if (!luhn(card())) p.card = "Numéro de carte invalide";
      if (!expiryOk(exp())) p.exp = "Date invalide ou dépassée (MM/AA)";
      if (!/^\d{3,4}$/.test(cvc())) p.cvc = "3 ou 4 chiffres";
      if (!holder().trim()) p.holder = "Nom du titulaire requis";
    }
    return p;
  };
  const err = (k: string) => (touched() ? problems()[k] : undefined);

  async function pay(e: SubmitEvent) {
    e.preventDefault();
    setTouched(true); setError(null);
    if (Object.keys(problems()).length || busy() || !store.cart().length) return;
    setBusy(true);
    try {
      if (createAcc() && !acc()) {
        const a = await api.register({ email: email().trim(), password: pwd(), first_name: first().trim(), last_name: last().trim() })
          .catch((x: ApiError) => { if (x.code !== "EMAIL_TAKEN") throw x; return null; });
        if (a) store.setAccount(a);
      }
      let payment: Record<string, string>;
      if (useStripe()) {
        const r = await stripe!.createPaymentMethod({ type: "card", card: (stripeBox as any).__card, billing_details: { name: `${first()} ${last()}`, email: email().trim() } });
        if (r.error || !r.paymentMethod) throw new ApiError(400, "CARD", r.error?.message ?? "Carte refusée par Stripe");
        payment = { method: "card", stripe_payment_method: r.paymentMethod.id, ...(r.paymentMethod.card ? { card_last4: r.paymentMethod.card.last4 } : {}) };
      } else {
        payment = { method: "card", card_last4: digits(card()).slice(-4), card_fingerprint: await fingerprint(card()) };
      }
      const order = await api.checkout({
        checkout_id: attemptId(), email: email().trim(), first_name: first().trim(), last_name: last().trim(),
        country_code: country(), phone: phone().trim() || null,
        lines: store.cart().map((l) => ({ product_id: l.productId, quantity: l.quantity })), payment,
      });
      newAttempt();
      store.clear();
      navigate(`/confirmation/${order.order_ref}?email=${encodeURIComponent(email().trim())}`);
    } catch (x) {
      const ex = x as ApiError;
      // Réponse définitive (refus, stock, blocage) : la prochaine tentative est une nouvelle commande.
      // Panne réseau ou 5xx : on garde la même clé, le nouvel essai ne pourra jamais débiter deux fois.
      if ([402, 403, 409, 422].includes(ex.status)) newAttempt();
      setError(ex.message);
    } finally { setBusy(false); }
  }

  return (
    <section class="section">
      <nav class="crumbs" aria-label="Fil d'Ariane"><a href="/">Accueil</a> / <span>Commande</span></nav>
      <h1>Paiement sécurisé</h1>
      <Show when={store.cart().length} fallback={<div class="notfound"><p>Votre panier est vide.</p><A href="/montres" class="btn">Découvrir les montres</A></div>}>
        <form class="checkout" onSubmit={pay} novalidate>
          <div class="co-main">
            <fieldset>
              <legend><span class="step">1</span>Coordonnées</legend>
              <Show when={!acc()}><p class="muted small">Déjà client ? <A href="/compte?retour=commande" title="Se connecter pour retrouver vos informations">Connectez-vous</A>, ou commandez simplement avec votre e-mail.</p></Show>
              <Field label="E-mail" error={err("email")} hint="Pour la confirmation et le suivi de votre commande">
                <input type="email" autocomplete="email" value={email()} onInput={(e) => setEmail(e.currentTarget.value)} disabled={!!acc()} required title="Adresse e-mail utilisée pour la confirmation et le suivi" />
              </Field>
              <div class="row2">
                <Field label="Prénom" error={err("first")}><input autocomplete="given-name" value={first()} onInput={(e) => setFirst(e.currentTarget.value)} required title="Prénom du destinataire" /></Field>
                <Field label="Nom" error={err("last")}><input autocomplete="family-name" value={last()} onInput={(e) => setLast(e.currentTarget.value)} required title="Nom du destinataire" /></Field>
              </div>
              <div class="row2">
                <Field label="Pays de livraison">
                  <select value={country()} onChange={(e) => setCountry(e.currentTarget.value)} title="Pays où la montre sera livrée">
                    <For each={COUNTRIES}>{([c, l]) => <option value={c}>{l}</option>}</For>
                  </select>
                </Field>
                <Field label="Téléphone (facultatif)" hint="Pour le livreur"><input type="tel" autocomplete="tel" value={phone()} onInput={(e) => setPhone(e.currentTarget.value)} title="Numéro joint au colis pour le livreur" /></Field>
              </div>
              <Show when={!acc()}>
                <label class="check" title="Facultatif : retrouvez vos commandes et commandez plus vite">
                  <input type="checkbox" checked={createAcc()} onChange={(e) => setCreateAcc(e.currentTarget.checked)} />
                  <span>Créer un compte pour suivre mes commandes <small class="muted">(facultatif)</small></span>
                </label>
                <Show when={createAcc()}>
                  <Field label="Mot de passe du compte" error={err("pwd")} hint="10 caractères minimum">
                    <input type="password" autocomplete="new-password" value={pwd()} onInput={(e) => setPwd(e.currentTarget.value)} minLength={10} title="Choisissez un mot de passe de 10 caractères minimum" />
                  </Field>
                </Show>
              </Show>
            </fieldset>

            <fieldset>
              <legend><span class="step">2</span>Paiement</legend>
              <p class="secure small"><Icon d={I.shield} size={16} />{useStripe() ? "Paiement traité par Stripe (mode test). Votre carte n'arrive jamais sur nos serveurs." : "Votre numéro de carte ne quitte jamais votre navigateur : seuls les 4 derniers chiffres sont transmis."}</p>
              <Show when={useStripe()} fallback={<>
                <Field label="Numéro de carte" error={err("card")}>
                  <input inputmode="numeric" autocomplete="cc-number" placeholder="1234 5678 9012 3456" value={card()} onInput={(e) => setCard(formatCard(e.currentTarget.value))} title="Numéro à 16 chiffres inscrit sur votre carte" />
                </Field>
                <div class="row3">
                  <Field label="Expiration" error={err("exp")}><input inputmode="numeric" autocomplete="cc-exp" placeholder="MM/AA" value={exp()} onInput={(e) => setExp(formatExpiry(e.currentTarget.value))} title="Mois et année d'expiration (MM/AA)" /></Field>
                  <Field label="Cryptogramme" error={err("cvc")}><input inputmode="numeric" autocomplete="cc-csc" placeholder="123" maxLength={4} value={cvc()} onInput={(e) => setCvc(digits(e.currentTarget.value))} title="3 chiffres au dos de la carte (4 pour American Express) ; jamais transmis" /></Field>
                  <Field label="Titulaire" error={err("holder")}><input autocomplete="cc-name" value={holder()} onInput={(e) => setHolder(e.currentTarget.value)} title="Nom tel qu'inscrit sur la carte" /></Field>
                </div>
                <p class="muted small demo-note" title="Mode démonstration : aucun débit réel">Démo : 4242 4242 4242 4242 est acceptée ; une carte se terminant par 0000 (ex. 4000 0000 0200 0000) est refusée.</p>
              </>}>
                <div class="stripe-box" ref={stripeBox} title="Champ carte sécurisé fourni par Stripe" />
                <Show when={stripeErr()}><p class="field-err">{stripeErr()}</p></Show>
                <p class="muted small demo-note">Carte de test Stripe : 4242 4242 4242 4242, date future, cryptogramme quelconque.</p>
              </Show>
            </fieldset>
          </div>

          <aside class="co-summary" aria-label="Récapitulatif">
            <h2>Récapitulatif</h2>
            <ul>
              <For each={store.cart()}>{(l) =>
                <li><span class="thumb small"><WatchVisual p={{ productId: l.productId, category: l.category, images: [] } as never} /><i>{l.quantity}</i></span>
                  <span class="grow"><small class="eyebrow">{l.brand}</small><b>{l.name}</b></span><b>{euros(l.unit_cents * l.quantity)}</b></li>}</For>
            </ul>
            <div class="sum"><span>Sous-total</span><span>{euros(store.total())}</span></div>
            <div class="sum"><span>Livraison</span><span>Offerte</span></div>
            <div class="sum total"><span>Total</span><b>{euros(store.total())}</b></div>
            <Show when={error()}><p class="alert" role="alert">{error()}</p></Show>
            <button class="btn block" type="submit" disabled={busy()} aria-busy={busy()} title="Valider et payer la commande">
              <Show when={busy()} fallback={`Payer ${euros(store.total())}`}><span class="spinner" /> Paiement en cours…</Show>
            </button>
            <p class="muted small center">En validant, vous acceptez nos conditions de vente. Retours gratuits sous 30 jours.</p>
          </aside>
        </form>
      </Show>
    </section>
  );
}

function Field(props: { label: string; error?: string; hint?: string; children: any }) {
  return (
    <label class={`field ${props.error ? "invalid" : ""}`}>
      <span class="field-label">{props.label}</span>
      {props.children}
      <Show when={props.error} fallback={<Show when={props.hint}><small class="muted">{props.hint}</small></Show>}><small class="field-err">{props.error}</small></Show>
    </label>
  );
}
