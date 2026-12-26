package dev.mur.app;

import android.content.Context;
import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.io.File;
import org.json.JSONObject;

/**
 * Controla el nodo MUR embebido (Python 3.13 vía Chaquopy) dentro de la app.
 *
 * El nodo corre en un hilo propio (lo arranca {@code mur_node.mobile}) y
 * persiste su identidad, base de datos y token en {@code filesDir/mur-node}.
 * Aquí solo se expone el puente Java -> Python que usan el plugin Capacitor
 * y el servicio en primer plano.
 */
public final class NodoLocal {

    private static final Object CANDADO = new Object();

    private NodoLocal() {}

    private static JSONObject estadoEnMemoria() {
        JSONObject obj = new JSONObject();
        try {
            obj.put("activo", false);
            obj.put("estado", "detenido");
            obj.put("iniciando", false);
            obj.put("error", "");
        } catch (Exception ignored) {
            // JSONObject.put sin claves nulas no falla
        }
        return obj;
    }

    private static PyObject modulo(Context ctx) {
        if (!Python.isStarted()) {
            Python.start(new AndroidPlatform(ctx.getApplicationContext()));
        }
        return Python.getInstance().getModule("mur_node.mobile");
    }

    /** Estado del nodo sin arrancar Python si nunca se inició. */
    public static JSONObject estado(Context ctx) {
        synchronized (CANDADO) {
            if (!Python.isStarted()) {
                return estadoEnMemoria();
            }
            try {
                String json = modulo(ctx).callAttr("estado_json").toString();
                return new JSONObject(json);
            } catch (Exception e) {
                JSONObject res = estadoEnMemoria();
                try {
                    res.put("estado", "error");
                    res.put("error", String.valueOf(e.getMessage()));
                } catch (Exception ignored) {}
                return res;
            }
        }
    }

    /** Arranca el nodo (idempotente). Devuelve el estado con token/url si quedó activo. */
    public static JSONObject iniciar(
        Context ctx, String name, String capabilities, String token, int port
    ) {
        synchronized (CANDADO) {
            try {
                String dataDir = new File(ctx.getFilesDir(), "mur-node").getAbsolutePath();
                PyObject res = modulo(ctx).callAttr(
                    "iniciar_json",
                    dataDir,
                    "0.0.0.0",
                    port,
                    name == null ? "" : name,
                    token == null ? "" : token,
                    capabilities == null ? "" : capabilities,
                    ""
                );
                return new JSONObject(res.toString());
            } catch (Exception e) {
                JSONObject res = estadoEnMemoria();
                try {
                    res.put("estado", "error");
                    res.put("error", e.getClass().getSimpleName() + ": " + e.getMessage());
                } catch (Exception ignored) {}
                return res;
            }
        }
    }

    /** Detiene el nodo y devuelve el estado resultante. */
    public static JSONObject detener(Context ctx) {
        synchronized (CANDADO) {
            if (!Python.isStarted()) {
                return estadoEnMemoria();
            }
            try {
                String json = modulo(ctx).callAttr("detener_json").toString();
                return new JSONObject(json);
            } catch (Exception e) {
                JSONObject res = estadoEnMemoria();
                try {
                    res.put("error", String.valueOf(e.getMessage()));
                } catch (Exception ignored) {}
                return res;
            }
        }
    }
}
