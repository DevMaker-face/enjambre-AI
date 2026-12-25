// Seguridad: incidentes, exportación de identidad con passphrase e importación.

import { useRef, useState } from "react";
import { exportarIdentidad, importarIdentidad, obtenerIncidentesSeguridad } from "../../api/mur";
import {
  Boton,
  Campo,
  EntradaTexto,
  EncabezadoPagina,
  Insignia,
  NotaError,
  Seccion,
  Tarjeta,
  Vacio,
} from "../../components/ui";
import { useAccion, usePolling } from "../../hooks/usePolling";
import { clasesSeveridad, fechaHora, idCorto } from "../../lib/format";

/** Convierte un archivo a base64 (por trozos, para no reventar la call stack). */
async function archivoABase64(archivo: File): Promise<string> {
  const bytes = new Uint8Array(await archivo.arrayBuffer());
  let binario = "";
  const tamanoTrozo = 0x8000;
  for (let inicio = 0; inicio < bytes.length; inicio += tamanoTrozo) {
    binario += String.fromCharCode(...bytes.subarray(inicio, inicio + tamanoTrozo));
  }
  return btoa(binario);
}

export function SecurityPage() {
  const incidentes = usePolling(() => obtenerIncidentesSeguridad(50), 8000);

  // Exportación de identidad.
  const [passphraseExport, setPassphraseExport] = useState("");
  const [avisoExport, setAvisoExport] = useState("");
  const exportar = useAccion(async () => {
    const blob = await exportarIdentidad(passphraseExport);
    const url = URL.createObjectURL(blob);
    const enlace = document.createElement("a");
    enlace.href = url;
    enlace.download = "mur-identity.murkey";
    document.body.appendChild(enlace);
    enlace.click();
    document.body.removeChild(enlace);
    URL.revokeObjectURL(url);
    setAvisoExport("Archivo mur-identity.murkey descargado ✓");
    setPassphraseExport("");
  });

  // Importación de identidad.
  const archivoRef = useRef<HTMLInputElement>(null);
  const [nombreArchivo, setNombreArchivo] = useState("");
  const [passphraseImport, setPassphraseImport] = useState("");
  const [avisoImport, setAvisoImport] = useState("");
  const importar = useAccion(async () => {
    const archivo = archivoRef.current?.files?.[0];
    if (!archivo) throw new Error("Selecciona un archivo de identidad (.murkey)");
    const archiveB64 = await archivoABase64(archivo);
    const resultado = await importarIdentidad(archiveB64, passphraseImport);
    setAvisoImport(resultado.note);
    setPassphraseImport("");
    setNombreArchivo("");
    if (archivoRef.current) archivoRef.current.value = "";
  });

  const lista = incidentes.datos?.incidents ?? [];

  return (
    <div>
      <EncabezadoPagina
        titulo="Seguridad"
        subtitulo="Incidentes y portabilidad de identidad"
      />

      <Seccion titulo="Incidentes">
        {incidentes.error && (
          <NotaError mensaje={incidentes.error} alReintentar={incidentes.refrescar} />
        )}
        {!incidentes.error && lista.length === 0 && (
          <Vacio>Sin incidentes registrados. 🎉</Vacio>
        )}
        <div className="flex flex-col gap-2">
          {lista.map((incidente) => (
            <Tarjeta key={incidente.id} className="p-3">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-slate-200">{incidente.category}</p>
                  <p className="mt-0.5 text-[11px] text-mur-apagado">
                    {fechaHora(incidente.ts)}
                    {incidente.actor && ` · actor ${idCorto(incidente.actor, 10)}`}
                  </p>
                </div>
                <span
                  className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${clasesSeveridad(incidente.severity)}`}
                >
                  {incidente.severity}
                </span>
              </div>
              {Object.keys(incidente.detail ?? {}).length > 0 && (
                <pre className="mt-2 max-h-32 overflow-auto rounded-lg bg-mur-campo p-2 text-[10px] text-slate-400">
                  {JSON.stringify(incidente.detail, null, 2)}
                </pre>
              )}
            </Tarjeta>
          ))}
        </div>
      </Seccion>

      <Seccion titulo="Exportar identidad">
        <Tarjeta className="flex flex-col gap-3">
          <p className="text-xs text-mur-apagado">
            Genera un archivo cifrado con tu identidad (claves privadas incluidas).
            Guárdalo en un lugar seguro: permite restaurar este MUR en otro nodo.
          </p>
          <Campo
            etiqueta="Passphrase de cifrado"
            ayuda="Nunca se envía al nodo en claro: cifra el archivo en el servidor con esta frase."
          >
            {(props) => (
              <EntradaTexto
                {...props}
                type="password"
                autoComplete="new-password"
                value={passphraseExport}
                onChange={(evento) => setPassphraseExport(evento.target.value)}
              />
            )}
          </Campo>
          {exportar.error && <NotaError mensaje={exportar.error} />}
          {avisoExport && <p className="text-xs text-emerald-300">{avisoExport}</p>}
          <Boton
            variante="secundario"
            cargando={exportar.cargando}
            disabled={passphraseExport.length < 4}
            onClick={() => void exportar.ejecutar()}
          >
            Exportar (.murkey)
          </Boton>
        </Tarjeta>
      </Seccion>

      <Seccion titulo="Importar identidad">
        <Tarjeta className="flex flex-col gap-3">
          <p className="text-xs text-mur-apagado">
            Restaura una identidad exportada previamente. El nodo reemplazará su
            identidad actual; reinícialo para que el transporte use las nuevas claves.
          </p>
          <Campo etiqueta="Archivo de identidad">
            {(props) => (
              <input
                {...props}
                ref={archivoRef}
                type="file"
                accept=".murkey,application/octet-stream"
                onChange={(evento) =>
                  setNombreArchivo(evento.target.files?.[0]?.name ?? "")
                }
                className="w-full text-xs text-slate-300 file:mr-3 file:min-h-[44px] file:rounded-xl file:border-0 file:bg-mur-campo file:px-4 file:text-xs file:text-slate-200"
              />
            )}
          </Campo>
          {nombreArchivo && (
            <p className="text-[11px] text-mur-apagado">Seleccionado: {nombreArchivo}</p>
          )}
          <Campo etiqueta="Passphrase de descifrado">
            {(props) => (
              <EntradaTexto
                {...props}
                type="password"
                autoComplete="off"
                value={passphraseImport}
                onChange={(evento) => setPassphraseImport(evento.target.value)}
              />
            )}
          </Campo>
          {importar.error && <NotaError mensaje={importar.error} />}
          {avisoImport && (
            <p className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-2 text-xs text-amber-200">
              {avisoImport}
            </p>
          )}
          <Boton
            variante="peligro"
            cargando={importar.cargando}
            disabled={!nombreArchivo || passphraseImport.length < 1}
            onClick={() => {
              if (window.confirm("¿Importar esta identidad? Reemplazará la actual del nodo.")) {
                void importar.ejecutar();
              }
            }}
          >
            Importar identidad
          </Boton>
        </Tarjeta>
      </Seccion>

      <p className="mt-2 flex items-center justify-center gap-2 text-center text-[11px] text-mur-apagado/60">
        <Insignia tono="neutral">solo UX</Insignia>
        La criptografía y las decisiones de seguridad viven en el nodo.
      </p>
    </div>
  );
}