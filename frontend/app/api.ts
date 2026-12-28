import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const origin = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");
const name = "quillnivo-session-v2";
let auth: SupabaseClient | undefined;

export function connectLibrary(config: { url: string; key: string }) {
  auth ??= createClient(config.url, config.key, {
    auth: { storage: window.sessionStorage, detectSessionInUrl: false },
  });
  return auth.auth;
}

export function forgetSession() {
  sessionStorage.removeItem(name);
  sessionStorage.removeItem("quillnivo-saved");
  sessionStorage.removeItem("quillnivo-selection");
}

function workspace() {
  // Keep open documents and chats when an existing tab loads the renamed app.
  if (
    !sessionStorage.getItem(name) &&
    sessionStorage.getItem("folio-session-v2")
  ) {
    for (const suffix of ["session-v2", "selection", "saved"]) {
      const oldKey = "folio-" + suffix;
      const value = sessionStorage.getItem(oldKey);
      if (value !== null) {
        sessionStorage.setItem("quillnivo-" + suffix, value);
        sessionStorage.removeItem(oldKey);
      }
    }
  }
  let key = sessionStorage.getItem(name);
  if (!key) {
    key = Array.from(crypto.getRandomValues(new Uint8Array(32)), (b) =>
      b.toString(16).padStart(2, "0"),
    ).join("");
    sessionStorage.setItem(name, key);
  }
  return key;
}

export async function api<T>(
  path: string,
  body?: FormData | object,
  method?: string,
): Promise<T> {
  const form = body instanceof FormData;
  const key = path === "/health" ? null : workspace();
  const session = key && auth ? await auth.auth.getSession() : null;
  if (session?.error)
    throw new Error("Unable to verify your session. Sign in again.");
  const token = session?.data.session?.access_token;
  if (path.startsWith("/library") && !token)
    throw new Error("Sign in to use your library.");
  const response = await fetch(origin + path, {
    method: method || (body ? "POST" : "GET"),
    headers: {
      ...(key ? { Authorization: "Bearer " + key } : {}),
      ...(token ? { "X-Library-Token": token } : {}),
      ...(form || !body ? {} : { "Content-Type": "application/json" }),
    },
    body: form ? body : body ? JSON.stringify(body) : undefined,
    cache: "no-store",
  }).catch(() => {
    throw new Error("The API is offline. Start the Python server to continue.");
  });
  if (key && key !== sessionStorage.getItem(name))
    throw new Error("This session has ended.");
  const result = await response.json().catch(() => {
    throw new Error("The service is unavailable. Please try again.");
  });
  if (!response.ok)
    throw new Error(
      typeof result.detail === "string"
        ? result.detail
        : "Request failed. Check the selected files.",
    );
  return result;
}
