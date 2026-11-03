-- =====================================================================
-- Service Boutique (site marchand) : schéma shop
-- Comptes clients FACULTATIFS : on peut commander en invité avec son e-mail. Les commandes sont rattachées
-- au client (orders.customers) par l'e-mail ; créer un compte plus tard avec le même e-mail retrouve l'historique.
-- Ces comptes sont séparés des comptes de la console (schéma auth) : un client n'a jamais de jeton staff.
-- =====================================================================
SET ROLE svc_shop;
SET search_path = shop;

CREATE TABLE IF NOT EXISTS accounts (
  account_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email         text NOT NULL UNIQUE CHECK (email = lower(email)),
  password_hash text NOT NULL,                              -- scrypt (sel aléatoire), jamais le mot de passe
  first_name    text NOT NULL,
  last_name     text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- Session = jeton opaque dans un cookie HttpOnly ; seule son empreinte SHA-256 est stockée.
CREATE TABLE IF NOT EXISTS sessions (
  token_hash  text PRIMARY KEY,
  account_id  uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
  expires_at  timestamptz NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_sessions_expiry ON sessions (expires_at);

RESET ROLE;
