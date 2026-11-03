// État partagé de la boutique : panier (mémorisé dans le navigateur), compte connecté, notifications.
import { createResource, createRoot, createSignal } from "solid-js";
import { api, type Account, type Product } from "./api";

export type CartLine = { productId: string; name: string; brand: string; category: string; unit_cents: number; quantity: number };
const KEY = "watchstore.cart";

const read = (): CartLine[] => { try { return JSON.parse(localStorage.getItem(KEY) ?? "[]"); } catch { return []; } };

export const store = createRoot(() => {
  const [cart, setCart] = createSignal<CartLine[]>(read());
  const save = (lines: CartLine[]) => { setCart(lines); try { localStorage.setItem(KEY, JSON.stringify(lines)); } catch { /* panier pour la session */ } };
  const [drawer, setDrawer] = createSignal(false);
  const [toast, setToast] = createSignal<string | null>(null);
  let t: ReturnType<typeof setTimeout> | undefined;
  const notify = (msg: string) => { setToast(msg); clearTimeout(t); t = setTimeout(() => setToast(null), 3200); };

  const [account, { mutate: setAccount, refetch: refreshAccount }] = createResource<Account | null>(() => api.me().catch(() => null));

  return {
    cart, drawer, setDrawer, toast, notify, account, setAccount, refreshAccount,
    count: () => cart().reduce((a, l) => a + l.quantity, 0),
    total: () => cart().reduce((a, l) => a + l.unit_cents * l.quantity, 0),
    add(p: Product, qty = 1) {
      const lines = [...cart()];
      const i = lines.findIndex((l) => l.productId === p.productId);
      if (i >= 0) lines[i] = { ...lines[i]!, quantity: Math.min(10, lines[i]!.quantity + qty) };
      else lines.push({ productId: p.productId, name: p.name, brand: p.brand, category: p.category, unit_cents: p.currentPrice.cents, quantity: qty });
      save(lines.slice(0, 20));
      setDrawer(true);
    },
    setQty(id: string, qty: number) { save(cart().map((l) => (l.productId === id ? { ...l, quantity: Math.max(1, Math.min(10, qty)) } : l))); },
    remove(id: string) { save(cart().filter((l) => l.productId !== id)); },
    clear() { save([]); },
  };
});
