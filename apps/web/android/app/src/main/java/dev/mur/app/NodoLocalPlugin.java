package dev.mur.app;

import android.Manifest;
import android.content.pm.PackageManager;
import android.os.Build;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.util.Iterator;
import org.json.JSONObject;

/**
 * Puente JS -> nodo MUR embebido.
 *
 * Métodos: estado(), iniciar({name?, capabilities?, token?, port?}),
 * detener(). Todos devuelven el estado del nodo (activo, estado, url, token,
 * ip, mur_id, nombre, ...).
 */
@CapacitorPlugin(name = "NodoLocal")
public class NodoLocalPlugin extends Plugin {

    @PluginMethod
    public void estado(PluginCall call) {
        call.resolve(convertir(NodoLocal.estado(getContext())));
    }

    @PluginMethod
    public void iniciar(PluginCall call) {
        String nombre = call.getString("name", "");
        String capacidades = call.getString("capabilities", "");
        String token = call.getString("token", "");
        Integer puerto = call.getInt("port", 8101);
        int puertoFinal = puerto == null ? 8101 : puerto;

        JSONObject res = NodoLocal.iniciar(
            getContext(), nombre, capacidades, token, puertoFinal
        );
        if (res.optBoolean("activo", false)) {
            pedirNotificaciones();
            try {
                NodoServicio.iniciar(getContext());
            } catch (Exception ignored) {
                // sin servicio en primer plano el nodo sigue vivo en la app
            }
        }
        call.resolve(convertir(res));
    }

    @PluginMethod
    public void detener(PluginCall call) {
        JSONObject res = NodoLocal.detener(getContext());
        try {
            NodoServicio.detener(getContext());
        } catch (Exception ignored) {
            // el servicio no estaba activo
        }
        call.resolve(convertir(res));
    }

    private void pedirNotificaciones() {
        try {
            if (
                Build.VERSION.SDK_INT >= 33 &&
                getActivity() != null &&
                ContextCompat.checkSelfPermission(
                    getContext(),
                    Manifest.permission.POST_NOTIFICATIONS
                ) != PackageManager.PERMISSION_GRANTED
            ) {
                ActivityCompat.requestPermissions(
                    getActivity(),
                    new String[] { Manifest.permission.POST_NOTIFICATIONS },
                    8101
                );
            }
        } catch (Exception ignored) {
            // permiso opcional: la notificación no es imprescindible
        }
    }

    private static JSObject convertir(JSONObject obj) {
        JSObject out = new JSObject();
        Iterator<String> it = obj.keys();
        while (it.hasNext()) {
            String clave = it.next();
            try {
                out.put(clave, obj.get(clave));
            } catch (Exception ignored) {
                // valor no serializable: se omite
            }
        }
        return out;
    }
}
