export const euros = (cents: number) => (cents / 100).toLocaleString("fr-FR", { style: "currency", currency: "EUR" });
export const date = (iso: string) => new Date(iso).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });

export const CATEGORIES = [
  { id: "automatique", api: "AUTOMATIQUE", label: "Automatiques", blurb: "Le mouvement mécanique, remonté par chaque geste." },
  { id: "quartz", api: "QUARTZ", label: "Quartz", blurb: "Précision et légèreté, au quotidien." },
  { id: "connectee", api: "CONNECTEE", label: "Connectées", blurb: "Votre activité et vos notifications au poignet." },
  { id: "bracelet", api: "BRACELET", label: "Bracelets", blurb: "Changez de style en quelques secondes." },
] as const;
export const categoryLabel = (api: string) => CATEGORIES.find((c) => c.api === api)?.label ?? api;

export const ORDER_STATUS: Record<string, string> = {
  pending: "Paiement en cours", paid: "Confirmée", preparing: "En préparation", shipped: "Expédiée",
  delivered: "Livrée", payment_failed: "Paiement refusé", cancelled: "Annulée",
};

// Libellés des caractéristiques (champs GraphQL du catalogue)
export const ATTR_LABELS: Record<string, [string, string?]> = {
  calibre: ["Calibre"], reserveMarcheH: ["Réserve de marche", "h"], etancheiteM: ["Étanchéité", "m"], diametreMm: ["Diamètre du boîtier", "mm"],
  materiauBoitier: ["Matériau du boîtier"], verre: ["Verre"], typePile: ["Pile"], bracelet: ["Bracelet"], autonomieJours: ["Autonomie", "jours"],
  os: ["Système"], capteurs: ["Capteurs"], compatibilite: ["Compatibilité"], etancheiteAtm: ["Étanchéité", "ATM"], ecran: ["Écran"],
  largeurMm: ["Largeur", "mm"], matiere: ["Matière"], boucle: ["Boucle"], couleur: ["Couleur"],
};
export const attrList = (a: Record<string, unknown>) =>
  Object.entries(a).filter(([k, v]) => k !== "__typename" && v != null && v !== "" && ATTR_LABELS[k])
    .map(([k, v]) => ({ label: ATTR_LABELS[k]![0], value: `${Array.isArray(v) ? v.join(", ") : String(v).replace(".", ",")}${ATTR_LABELS[k]![1] ? ` ${ATTR_LABELS[k]![1]}` : ""}` }));
