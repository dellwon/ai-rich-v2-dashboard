import { initializeApp } from "firebase/app";
import { getAuth, GoogleAuthProvider } from "firebase/auth";
import { getFirestore } from "firebase/firestore";

const firebaseConfig = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY || "AIzaSyAI9V_tyV57gJmoKVOCse-ZNASiDqaib2c",
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN || "ai-rich-v2-dashboard.firebaseapp.com",
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID || "ai-rich-v2-dashboard",
  storageBucket: import.meta.env.VITE_FIREBASE_STORAGE_BUCKET || "ai-rich-v2-dashboard.firebasestorage.app",
  messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID || "433759236612",
  appId: import.meta.env.VITE_FIREBASE_APP_ID || "1:433759236612:web:4bcf34fe53605201f6bb51",
};

export const OWNER_EMAIL = "dellwon@gmail.com";

export const app = initializeApp(firebaseConfig);
export const auth = getAuth(app);
export const googleProvider = new GoogleAuthProvider();
googleProvider.setCustomParameters({ prompt: "select_account" });
export const db = getFirestore(app);
