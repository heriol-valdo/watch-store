/*
 * Carte bancaire. Deux modes, choisis par le serveur (/api/config) :
 * - simulation : le numéro reste dans le navigateur ; on n'envoie que les 4 derniers chiffres et une empreinte SHA-256
 *   (elle permet à la détection de fraude de compter les cartes différentes, sans jamais connaître le numéro) ;
 * - Stripe (mode test) : le champ carte est un iframe Stripe ; on n'envoie que l'identifiant pm_... du moyen de paiement.
 * Fonctions : luhn (clé de contrôle), expiryOk (MM/AA non dépassé), formatCard / formatExpiry (saisie),
 *   fingerprint (SHA-256 hexadécimal de « watchstore:<chiffres> », 64 caractères, format attendu par shop),
 *   loadStripe (charge https://js.stripe.com/v3/ une seule fois ; seul script tiers autorisé par la CSP de nginx.conf).
 * Utilisé par pages/Checkout.tsx. Côté serveur : Payments (simulation : refus si la carte finit par 0000) ou Stripe.
 */

export const digits = (s: string) => s.replace(/\D/g, "");

/** Clé de Luhn : écarte les fautes de frappe avant tout envoi. */
export function luhn(num: string) {
  const d = digits(num);
  if (d.length < 13 || d.length > 19) return false;
  let sum = 0;
  for (let i = 0; i < d.length; i++) {
    let n = Number(d[d.length - 1 - i]);
    if (i % 2) { n *= 2; if (n > 9) n -= 9; }
    sum += n;
  }
  return sum % 10 === 0;
}

export function expiryOk(mmYY: string) {
  const m = /^(\d{2})\s*\/\s*(\d{2})$/.exec(mmYY.trim());
  if (!m) return false;
  const month = Number(m[1]), year = 2000 + Number(m[2]);
  if (month < 1 || month > 12) return false;
  const now = new Date();
  return year > now.getFullYear() || (year === now.getFullYear() && month >= now.getMonth() + 1);
}

export const formatCard = (s: string) => digits(s).slice(0, 19).replace(/(\d{4})(?=\d)/g, "$1 ");
export const formatExpiry = (s: string) => { const d = digits(s).slice(0, 4); return d.length > 2 ? `${d.slice(0, 2)}/${d.slice(2)}` : d; };

export async function fingerprint(num: string) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(`watchstore:${digits(num)}`));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// ---- Stripe.js (chargé seulement si une clé publique de test est configurée)
type StripeCard = { mount: (el: HTMLElement) => void; on: (ev: string, cb: (e: any) => void) => void; destroy: () => void };
type Stripe = { elements: (o?: unknown) => { create: (t: string, o?: unknown) => StripeCard };
  createPaymentMethod: (o: unknown) => Promise<{ paymentMethod?: { id: string; card?: { last4: string } }; error?: { message: string } }> };

let loading: Promise<Stripe> | null = null;
export function loadStripe(key: string): Promise<Stripe> {
  loading ??= new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://js.stripe.com/v3/";
    s.onload = () => resolve((window as any).Stripe(key) as Stripe);
    s.onerror = () => { loading = null; reject(new Error("Stripe n'a pas pu être chargé")); };
    document.head.appendChild(s);
  });
  return loading;
}
