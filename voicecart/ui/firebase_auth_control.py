"""Inline Firebase Authentication component for Streamlit."""

import streamlit as st


_FIREBASE_AUTH_COMPONENT = st.components.v2.component(
    "voicecart_firebase_auth",
    html="""
<section class="auth-card">
  <div id="auth-status" class="status" role="status" aria-live="polite">Connecting to Firebase…</div>
  <form id="auth-form" autocomplete="on">
    <label id="name-label" hidden for="name">Full name</label>
    <input id="name" name="name" type="text" autocomplete="name" placeholder="Full name" hidden />
    <label for="email">Email</label>
    <input id="email" name="email" type="email" autocomplete="email" placeholder="you@example.com" required />
    <label for="password">Password</label>
    <input id="password" name="password" type="password" autocomplete="current-password" minlength="8" required />
    <button id="submit" type="submit" disabled>Sign in</button>
  </form>
  <button id="google" type="button" class="secondary" disabled>Continue with Google</button>
  <button id="mode" type="button" class="link" hidden>Create an account</button>
  <button id="signout" type="button" class="secondary" hidden>Sign out</button>
</section>
""",
    css="""
:host { display:block; font-family:var(--st-font,system-ui,sans-serif); color:var(--st-text-color,#17212b); }
.auth-card { display:grid; gap:.75rem; padding:.25rem 0; }
.status { min-height:1.3rem; color:var(--st-text-color,#17212b); font-size:.9rem; }
form { display:grid; gap:.45rem; }
[hidden] { display:none !important; }
label { font-size:.82rem; font-weight:650; }
input { width:100%; box-sizing:border-box; min-height:2.6rem; border:1px solid #c8d1d5; border-radius:.55rem; padding:.6rem .7rem; color:var(--st-text-color,#17212b); background:var(--st-background-color,#fff); }
button { min-height:2.7rem; border:0; border-radius:.6rem; padding:.6rem .8rem; background:var(--st-primary-color,#146c54); color:#fff; font-weight:700; cursor:pointer; }
button.secondary { background:transparent; color:var(--st-text-color,#17212b); border:1px solid #c8d1d5; }
#signout { width:100%; border-radius:.85rem; }
button.link { min-height:auto; justify-self:start; padding:.2rem 0; background:transparent; color:var(--st-primary-color,#146c54); text-decoration:underline; }
button:disabled { opacity:.55; cursor:not-allowed; }
""",
    js="""
const instances = new WeakMap();

function createInstance(parentElement, setTriggerValue) {
  const instance = {
    initialized: false,
    mode: "signin",
    lastToken: "",
    wasSignedIn: false,
    auth: null,
    modules: null,
  };
  instance.status = parentElement.querySelector("#auth-status");
  instance.form = parentElement.querySelector("#auth-form");
  instance.name = parentElement.querySelector("#name");
  instance.nameLabel = parentElement.querySelector("#name-label");
  instance.email = parentElement.querySelector("#email");
  instance.password = parentElement.querySelector("#password");
  instance.submit = parentElement.querySelector("#submit");
  instance.google = parentElement.querySelector("#google");
  instance.modeButton = parentElement.querySelector("#mode");
  instance.signout = parentElement.querySelector("#signout");
  instance.emit = (value) => setTriggerValue("auth_event", { ...value, eventId: `${Date.now()}-${Math.random()}` });

  instance.setMode = (mode) => {
    instance.mode = mode;
    const registering = mode === "register";
    instance.status.hidden = false;
    instance.name.hidden = !registering;
    instance.nameLabel.hidden = !registering;
    instance.password.autocomplete = registering ? "new-password" : "current-password";
    instance.submit.textContent = registering ? "Create account" : "Sign in";
    instance.modeButton.textContent = registering ? "Already have an account? Sign in" : "Create an account";
    instance.status.textContent = registering ? "Create your VoiceCart account with Firebase." : "Sign in with your Firebase account.";
  };

  instance.errorMessage = (error) => {
    const messages = {
      "auth/email-already-in-use": "An account already uses this email. Sign in instead.",
      "auth/invalid-credential": "Email or password is incorrect.",
      "auth/invalid-email": "Enter a valid email address.",
      "auth/weak-password": "Use a password with at least 8 characters.",
      "auth/popup-closed-by-user": "Google sign-in was closed before it finished.",
      "auth/popup-blocked": "Allow the Google sign-in popup and try again.",
      "auth/unauthorized-domain": "Add localhost to Firebase Authentication's authorized domains.",
      "auth/operation-not-allowed": "Enable this sign-in method in Firebase Authentication settings.",
      "auth/network-request-failed": "Could not reach Firebase. Check your internet connection.",
    };
    return messages[error?.code] || "Firebase sign-in failed. Check the Firebase Authentication settings and try again.";
  };

  instance.trackUser = async (user) => {
    if (user) {
      instance.wasSignedIn = true;
      instance.status.textContent = "";
      instance.status.hidden = true;
      instance.form.hidden = true;
      instance.google.hidden = true;
      instance.modeButton.hidden = true;
      instance.signout.hidden = false;
      const token = await user.getIdToken();
      if (token !== instance.lastToken) {
        instance.lastToken = token;
        instance.emit({ type: "token", id_token: token });
      }
    } else {
      instance.status.hidden = false;
      instance.form.hidden = false;
      instance.google.hidden = false;
      instance.modeButton.hidden = false;
      instance.signout.hidden = true;
      if (instance.wasSignedIn) {
        instance.wasSignedIn = false;
        instance.lastToken = "";
        instance.emit({ type: "signed_out" });
      }
      instance.setMode(instance.mode);
    }
  };

  instance.form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!instance.auth || !instance.modules) return;
    const email = instance.email.value.trim();
    const password = instance.password.value;
    const { createUserWithEmailAndPassword, signInWithEmailAndPassword, updateProfile } = instance.modules;
    instance.submit.disabled = true;
    instance.google.disabled = true;
    instance.status.textContent = instance.mode === "register" ? "Creating account with Firebase…" : "Signing in with Firebase…";
    try {
      if (instance.mode === "register") {
        const name = instance.name.value.trim();
        if (!name) throw { code: "auth/invalid-display-name" };
        const credential = await createUserWithEmailAndPassword(instance.auth, email, password);
        await updateProfile(credential.user, { displayName: name });
        instance.name.value = "";
      } else {
        await signInWithEmailAndPassword(instance.auth, email, password);
      }
      instance.password.value = "";
    } catch (error) {
      instance.status.textContent = error?.code === "auth/invalid-display-name" ? "Enter your full name." : instance.errorMessage(error);
      instance.submit.disabled = false;
      instance.google.disabled = false;
    }
  });

  instance.google.addEventListener("click", async () => {
    if (!instance.auth || !instance.modules) return;
    instance.submit.disabled = true;
    instance.google.disabled = true;
    instance.status.textContent = "Opening Google sign-in…";
    try {
      await instance.modules.signInWithPopup(instance.auth, new instance.modules.GoogleAuthProvider());
    } catch (error) {
      instance.status.textContent = instance.errorMessage(error);
      instance.submit.disabled = false;
      instance.google.disabled = false;
    }
  });

  instance.modeButton.addEventListener("click", () => instance.setMode(instance.mode === "register" ? "signin" : "register"));
  instance.signout.addEventListener("click", async () => {
    if (!instance.auth || !instance.modules) return;
    instance.signout.disabled = true;
    try {
      await instance.modules.signOut(instance.auth);
    } catch (_) {
      instance.status.textContent = "Could not sign out of Firebase. Please try again.";
      instance.signout.disabled = false;
    }
  });
  return instance;
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  let instance = instances.get(parentElement);
  if (!instance) {
    instance = createInstance(parentElement, setTriggerValue);
    instances.set(parentElement, instance);
  }
  if (instance.initialized) return;
  const config = data?.firebaseConfig || {};
  if (!["apiKey", "authDomain", "projectId", "appId"].every((key) => config[key])) {
    instance.status.textContent = "Firebase web app settings are missing. See the Firebase setup section in README.md.";
    return;
  }
  instance.initialized = true;
  (async () => {
    try {
      const version = "11.10.0";
      const [appSdk, authSdk] = await Promise.all([
        import(`https://www.gstatic.com/firebasejs/${version}/firebase-app.js`),
        import(`https://www.gstatic.com/firebasejs/${version}/firebase-auth.js`),
      ]);
      const app = appSdk.getApps().find((candidate) => candidate.name === "voicecart") || appSdk.initializeApp(config, "voicecart");
      const auth = authSdk.getAuth(app);
      instance.auth = auth;
      instance.modules = authSdk;
      authSdk.onIdTokenChanged(auth, (user) => instance.trackUser(user).catch(() => {
        instance.status.textContent = "Could not read the Firebase sign-in state. Reload this page and try again.";
      }));
      instance.submit.disabled = false;
      instance.google.disabled = false;
      instance.modeButton.hidden = false;
      instance.setMode(instance.mode);
    } catch (_) {
      instance.status.textContent = "Could not load Firebase. Check your internet connection and Firebase web app settings.";
      instance.submit.disabled = true;
      instance.google.disabled = true;
    }
  })();
}
""",
)


def firebase_auth_control(firebase_config: dict, *, key: str):
    """Mount Firebase sign-in controls and return a one-shot auth event."""
    result = _FIREBASE_AUTH_COMPONENT(
        data={"firebaseConfig": firebase_config},
        key=key,
        on_auth_event_change=lambda: None,
    )
    return result.auth_event
