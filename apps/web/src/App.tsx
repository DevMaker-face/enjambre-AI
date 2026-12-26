// Raíz de la app: sesión (login), enrutado por hash y marco mobile-first.

import { useEffect, useState } from "react";
import { borrarToken, guardarBaseUrl, guardarToken, obtenerToken } from "./api/client";
import { pestanaDe, useHashRuta } from "./hooks/useHashRuta";
import { BottomNav } from "./components/BottomNav";
import { LoginPage } from "./pages/LoginPage";
import { HomePage } from "./pages/HomePage";
import { NetworkPage } from "./pages/NetworkPage";
import { MessagesPage } from "./pages/MessagesPage";
import { CollaboratePage } from "./pages/CollaboratePage";
import { MorePage } from "./pages/MorePage";

export default function App() {
  const [token, setToken] = useState(obtenerToken);
  const [configurado, setConfigurado] = useState(false);
  const ruta = useHashRuta();

  // Manejar deep link mur://config?url=...&token=... al iniciar
  useEffect(() => {
    const href = typeof window !== "undefined" ? window.location.href : "";
    if (href.startsWith("mur://config")) {
      try {
        const url = new URL(href.replace("mur://", "https://"));
        const urlNodo = url.searchParams.get("url");
        const tokenNodo = url.searchParams.get("token");
        if (urlNodo && tokenNodo) {
          guardarBaseUrl(urlNodo);
          guardarToken(tokenNodo);
          setToken(tokenNodo);
          // Limpiar la URL del navegador para no dejar el deep link
          window.history.replaceState({}, "", "/");
          setConfigurado(true);
        }
      } catch {
        // Si falla el parseo, ignorar y dejar que el login maneje la entrada manual
      }
    }
  }, []);

  if (!token && !configurado) {
    return <LoginPage alConectar={() => setToken(obtenerToken())} />;
  }

  const pestana = pestanaDe(ruta);
  const alDesconectar = () => {
    borrarToken();
    setToken("");
    window.location.hash = "#/";
  };

  let contenido: JSX.Element;
  switch (pestana) {
    case "red":
      contenido = <NetworkPage />;
      break;
    case "mensajes":
      contenido = <MessagesPage />;
      break;
    case "colaborar":
      contenido = <CollaboratePage />;
      break;
    case "mas":
      contenido = <MorePage ruta={ruta} alDesconectar={alDesconectar} />;
      break;
    default:
      contenido = <HomePage />;
  }

  return (
    <div className="flex min-h-screen justify-center bg-mur-exterior">
      <div className="flex min-h-screen w-full max-w-[480px] flex-col bg-mur-fondo shadow-[0_0_80px_rgba(0,0,0,0.55)]">
        <main className="flex-1 px-4 pb-6 pt-5">{contenido}</main>
        <BottomNav pestanaActiva={pestana === "" ? "/" : `/${pestana}`} />
      </div>
    </div>
  );
}
