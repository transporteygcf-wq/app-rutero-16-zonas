import re
import urllib.parse
import googlemaps
import pandas as pd
import streamlit as st
from streamlit_gsheets import GSheetsConnection

st.set_page_config(
    page_title="Rutero 16 Zonas - Bodega Fija", page_icon="🚚", layout="wide"
)

# Conexión a Google Sheets y Google Maps
conn = st.connection("gsheets", type=GSheetsConnection)
API_KEY = st.secrets["GOOGLE_MAPS_API_KEY"]
gmaps = googlemaps.Client(key=API_KEY)

# ==========================================
# CONFIGURACIÓN DEL PUNTO DE SALIDA FIJO
# ==========================================
BODEGA_FIJA = "Parque Principal, Bello, Antioquia, Colombia"


def limpiar_direccion(dir_texto, municipio="Bello"):
  texto = str(dir_texto).strip()
  texto = re.sub(r"\b(Cr|Cra|Kr|K)\b\.?", "Carrera", texto, flags=re.IGNORECASE)
  texto = re.sub(r"\b(Cl|Cll)\b\.?", "Calle", texto, flags=re.IGNORECASE)
  texto = re.sub(r"\b(Dg|Diag)\b\.?", "Diagonal", texto, flags=re.IGNORECASE)
  texto = re.sub(r"\b(Tv|Transv)\b\.?", "Transversal", texto, flags=re.IGNORECASE)
  return f"{texto}, {municipio}, Antioquia, Colombia"


modo = st.sidebar.radio(
    "Perfil de acceso:", ["🚚 Conductor (Ruta)", "💻 Oficina (Cargar Excel)"]
)

# ==========================================
# VISTA 1: OFICINA (CARGA SEMANAL)
# ==========================================
if modo == "💻 Oficina (Cargar Excel)":
  st.title("💻 Carga de Rutero Semanal (Zonas 1 a 16)")
  st.info(f"📍 **Punto de salida fijo configurado:** {BODEGA_FIJA}")

  archivo = st.file_uploader("Sube el rutero de los 8 días (.xlsx)", type=["xlsx"])

  if archivo:
    df_nuevo = pd.read_excel(archivo)
    st.write("Vista previa:", df_nuevo.head(5))

    if st.button("🚀 Publicar Rutero Semanal"):
      with st.spinner("Guardando las 16 zonas en la nube..."):
        if "Orden" not in df_nuevo.columns:
          df_nuevo["Orden"] = range(1, len(df_nuevo) + 1)
        if "Estado" not in df_nuevo.columns:
          df_nuevo["Estado"] = "Pendiente"
        if "Prioridad" not in df_nuevo.columns:
          df_nuevo["Prioridad"] = False
        if "Observacion_Conductor" not in df_nuevo.columns:
          df_nuevo["Observacion_Conductor"] = ""

        conn.update(worksheet="Rutero", data=df_nuevo)
        st.success("✅ ¡Rutero publicado! Los conductores ya pueden consultarlo.")

# ==========================================
# VISTA 2: CONDUCTOR (CELULAR EN CALLE)
# ==========================================
else:
  st.title("🚚 Mi Ruta del Día")
  st.caption(f"🚩 Salida desde: **{BODEGA_FIJA}**")

  df = conn.read(worksheet="Rutero", ttl=0)

  zonas_disponibles = [f"Zona {i}" for i in range(1, 17)]
  zona_seleccionada = st.selectbox("Selecciona tu Zona:", zonas_disponibles)

  df_zona = df[df["Zona"].astype(str).str.strip() == zona_seleccionada].copy()

  if df_zona.empty:
    st.warning(f"No hay entregas programadas para {zona_seleccionada}.")
  else:
    ver_entregados = st.checkbox("Ver clientes ya entregados", value=False)
    df_vista = (
        df_zona
        if ver_entregados
        else df_zona[df_zona["Estado"] != "Entregado"].copy()
    )

    if st.button("⚡ Optimizar Ruta desde Bodega", type="primary"):
      with st.spinner("Calculando mejor recorrido en Google Maps..."):
        pendientes = df_vista[df_vista["Estado"] == "Pendiente"].copy()
        pospuestos = df_vista[df_vista["Estado"] == "Pospuesto"].copy()

        prioritarios = pendientes[pendientes["Prioridad"] == True].copy()
        normales = pendientes[pendientes["Prioridad"] == False].copy()

        def optimizar_tramo(sub_df, origen_actual):
          if len(sub_df) <= 1:
            return sub_df
          dirs = [
              limpiar_direccion(
                  row["Direccion"], row.get("Municipio", "Bello")
              )
              for _, row in sub_df.iterrows()
          ]
          res = gmaps.directions(
              origin=origen_actual,
              destination=dirs[-1],
              waypoints=dirs[:-1],
              optimize_waypoints=True,
              mode="driving",
          )
          orden_opt = res[0]["waypoint_order"] + [len(dirs) - 1]
          return sub_df.iloc[orden_opt]

        prio_opt = optimizar_tramo(prioritarios, BODEGA_FIJA)

        punto_enlace = (
            limpiar_direccion(prio_opt.iloc[-1]["Direccion"])
            if not prio_opt.empty
            else BODEGA_FIJA
        )
        norm_opt = optimizar_tramo(normales, punto_enlace)

        df_reordenado = pd.concat([prio_opt, norm_opt, pospuestos])
        df_reordenado["Orden"] = range(1, len(df_reordenado) + 1)

        df.update(df_reordenado)
        conn.update(worksheet="Rutero", data=df)
        st.rerun()

    st.subheader("📋 Paradas de la Zona")
    df_vista = df_vista.sort_values(by="Orden")

    df_editado = st.data_editor(
        df_vista[[
            "Orden",
            "Prioridad",
            "Nombre_Comercial",
            "Direccion",
            "Horario",
            "Mercadeo",
            "Estado",
            "Observacion_Conductor",
        ]],
        column_config={
            "Orden": st.column_config.NumberColumn("Orden", min_value=1, step=1),
            "Prioridad": st.column_config.CheckboxColumn("Prioridad"),
            "Estado": st.column_config.SelectboxColumn(
                options=["Pendiente", "Entregado", "Pospuesto"]
            ),
        },
        disabled=["Nombre_Comercial", "Direccion", "Horario", "Mercadeo"],
        use_container_width=True,
        key="tabla_ruta",
    )

    if st.button("💾 Guardar Ajustes Manuales"):
      df.update(df_editado)
      conn.update(worksheet="Rutero", data=df)
      st.success("Ruta actualizada.")
      st.rerun()

    st.subheader("🗺️ Iniciar Navegación en Google Maps")
    lista_gps = df_editado[df_editado["Estado"] == "Pendiente"].sort_values(
        by="Orden"
    )

    if not lista_gps.empty:
      direcciones_gps = [
          limpiar_direccion(row["Direccion"], row.get("Municipio", "Bello"))
          for _, row in lista_gps.iterrows()
      ]

      for i in range(0, len(direcciones_gps), 9):
        tramo = direcciones_gps[i : i + 9]
        inicio_tramo = BODEGA_FIJA if i == 0 else direcciones_gps[i - 1]
        destino_tramo = tramo[-1]
        intermedios = tramo[:-1]

        origen_enc = urllib.parse.quote(inicio_tramo)
        destino_enc = urllib.parse.quote(destino_tramo)
        waypoints_enc = "|".join([urllib.parse.quote(p) for p in intermedios])

        url_maps = f"https://google.com{origen_enc}&destination={destino_enc}"
        if waypoints_enc:
          url_maps += f"&waypoints={waypoints_enc}"

        st.link_button(
            f"📍 Abrir Tramo {i//9 + 1} en Google Maps ({len(tramo)} paradas)",
            url_maps,
        )
