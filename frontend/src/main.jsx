"use strict";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
// React application entry point and global style loader.
import "./index.css";
import { AuthProvider } from "./AuthContext.jsx";
import App from "./App.jsx";
createRoot(document.getElementById("root")).render(
  <StrictMode>
    <AuthProvider>
      <App />
    </AuthProvider>
  </StrictMode>
);
