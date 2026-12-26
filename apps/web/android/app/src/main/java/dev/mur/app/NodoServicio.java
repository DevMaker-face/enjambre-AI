package dev.mur.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.IBinder;
import androidx.core.app.NotificationCompat;
import androidx.core.content.ContextCompat;

/**
 * Servicio en primer plano que mantiene vivo el proceso de la app mientras
 * este móvil actúa como nodo MUR (aunque la app quede en segundo plano).
 *
 * El servidor del nodo lo gestiona {@link NodoLocal}; este servicio solo
 * muestra la notificación persistente y evita que el sistema mate el proceso.
 */
public class NodoServicio extends Service {

    public static final String CANAL = "mur_nodo_local";
    public static final int NOTIFICACION_ID = 8101;

    public static void iniciar(Context ctx) {
        Context app = ctx.getApplicationContext();
        ContextCompat.startForegroundService(app, new Intent(app, NodoServicio.class));
    }

    public static void detener(Context ctx) {
        Context app = ctx.getApplicationContext();
        app.stopService(new Intent(app, NodoServicio.class));
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        try {
            NotificationManager nm = getSystemService(NotificationManager.class);
            if (nm != null && nm.getNotificationChannel(CANAL) == null) {
                NotificationChannel canal = new NotificationChannel(
                    CANAL,
                    "Nodo MUR local",
                    NotificationManager.IMPORTANCE_LOW
                );
                canal.setDescription("Mantiene activo el nodo MUR de este móvil");
                nm.createNotificationChannel(canal);
            }
            Intent abrir = new Intent(this, MainActivity.class);
            PendingIntent pendiente = PendingIntent.getActivity(
                this,
                0,
                abrir,
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT
            );
            Notification notificacion = new NotificationCompat.Builder(this, CANAL)
                .setContentTitle("MUR · Nodo local activo")
                .setContentText("Este móvil es un nodo de la red MUR")
                .setSmallIcon(R.mipmap.ic_launcher)
                .setContentIntent(pendiente)
                .setOngoing(true)
                .setPriority(NotificationCompat.PRIORITY_LOW)
                .build();
            startForeground(NOTIFICACION_ID, notificacion);
        } catch (Exception e) {
            // Si el sistema no permite el primer plano, el nodo sigue
            // funcionando mientras la app permanezca visible.
        }
        return START_NOT_STICKY;
    }

    @Override
    public void onDestroy() {
        try {
            stopForeground(STOP_FOREGROUND_REMOVE);
        } catch (Exception ignored) {
            // el servicio ya no estaba en primer plano
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
