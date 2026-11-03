import "pretendard-gov/dist/web/variable/pretendardvariable-gov-dynamic-subset.css";
import "@fontsource/jetbrains-mono/latin-400.css";
import "@fontsource/jetbrains-mono/latin-500.css";
import "@fontsource/jetbrains-mono/latin-600.css";
import "@fontsource/jetbrains-mono/latin-700.css";
import "./styles/tokens.css";
import "./styles/poc-ui.css";
import "./styles/pages.css";
import "./styles/watt-tokens.css";
import "./styles/home.css";
import "./styles/pages-w.css";
import "./styles/reports.css";
import "./styles/v4-tokens.css";
import "./styles/v4-shell.css";
import "./styles/v4-main.css";
import "./styles/v4-answer.css";
import "./styles/v4-login.css";
import "./styles/v4-landing.css";
import "./styles/smp.css";
import "./styles/m-mobile.css"; // 휴대폰 화면(767px 이하) 틀·카드·바텀시트. 맨 마지막에 둔다

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";

import App from "./App.jsx";
import AuthProvider from "./components/AuthProvider.jsx";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <App />
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
);
