# app.py unificado (comentado por bloques y funciones)
from flask import (
    Flask, render_template, request, redirect, url_for, session, jsonify, flash, send_file
)
from flask_mysqldb import MySQL
from flask_mail import Mail, Message
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import uuid
import io

# Reportes
from reportlab.platypus import SimpleDocTemplate, Table, Paragraph, Spacer
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
import openpyxl

# ------------------ CONFIG ------------------
# Aquí se configura la app Flask, la conexión a MySQL y el servicio de correo.
# También se define la secret_key para sesiones.
app = Flask(__name__, template_folder="template")

app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = ''
app.config['MYSQL_DB'] = 'parrilla51'
app.config['MYSQL_CURSORCLASS'] = 'DictCursor'

mysql = MySQL(app)

app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = 'andresfariasa@juandelcorral.edu.co'
app.config['MAIL_PASSWORD'] = 'ekyxnfjsubefudgm'
mail = Mail(app)

app.secret_key = "pinchellave"

# ------------------ DECORADOR LOGIN ------------------
# Decorador para proteger rutas que requieren autenticación.
# Si no hay sesión con 'logueado', redirige al login y muestra aviso.
def login_requerido(f):
    @wraps(f)
    def decorador(*args, **kwargs):
        if 'logueado' not in session:
            flash("Debes iniciar sesión primero", "warning")
            # pedimos que la app tenga un endpoint 'login' o 'index' - ambos registrados abajo
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorador

# ------------------ AUTENTICACIÓN (ruta raíz) ------------------
# La misma vista maneja '/' y '/login' (registrada también como endpoint 'login').
# - GET: muestra template index.html
# - POST: procesa login (busca usuario activo y valida contraseña)
@app.route('/', methods=['GET', 'POST'])
def index():
    # Manejo login si se hace POST (compatible con formularios que hagan action a '/')
    if request.method == 'POST':
        correo = request.form.get('txtCorreo')
        password = request.form.get('txtPassword')
        cur = mysql.connection.cursor()
        cur.execute('SELECT * FROM usuarios WHERE correo=%s AND estado="activo"', (correo,))
        account = cur.fetchone()
        if account and check_password_hash(account.get('contraseña', ''), password):
            # Crear sesión y guardar datos importantes
            session['logueado'] = True
            session['id_usuario'] = account['id_usuario']
            session['nombre'] = account['nombre']   
            session['rol'] = account.get('rol', 'cliente')
            # redirigir según rol
            if session['rol'] == 'administrador':
                return redirect(url_for("admin_dashboard"))
            elif session['rol'] == 'cliente':
                return redirect(url_for("cliente_dashboard"))
            elif session['rol'] == 'empleado':
                return redirect(url_for("empleado_dashboard"))
        else:
            # Mensaje sencillo si falla autenticación o cuenta no está activa
            return render_template('index.html', mensaje="Usuario o contraseña incorrectos, o cuenta no activada")
    return render_template('index.html')

# Registrar alias '/login' con endpoint 'login' apuntando a la misma vista index
app.add_url_rule('/login', endpoint='login', view_func=index, methods=['GET','POST'])

# Ruta para mostrar formulario de registro
@app.route('/registro')
def registro():
    return render_template('registro.html')

# Guardar usuario: recibe datos del formulario, encripta contraseña, crea token
# y envía correo de activación con enlace que apunta a /activar/<token>
@app.route('/guardar-usuario', methods=["POST"])
def guardar_usuario():
    nombre = request.form['nombre']
    apellido = request.form['apellido']
    telefono = request.form['telefono']
    direccion = request.form['direccion']
    correo = request.form['correo']
    password = request.form['password']
    rol = request.form.get('rol', 'cliente')

    password_hash = generate_password_hash(password)
    token = str(uuid.uuid4())

    cur = mysql.connection.cursor()
    cur.execute("""
        INSERT INTO usuarios(nombre, apellido, telefono, direccion, correo, contraseña, rol, estado, token_activacion)
        VALUES(%s,%s,%s,%s,%s,%s,%s,'inactivo',%s)
    """, (nombre, apellido, telefono, direccion, correo, password_hash, rol, token))
    mysql.connection.commit()

    enlace = url_for('activar_cuenta', token=token, _external=True)
    try:
        msg = Message('Activa tu cuenta', sender=app.config['MAIL_USERNAME'], recipients=[correo])
        msg.body = f'Hola {nombre}, haz clic en el siguiente enlace para activar tu cuenta:\n{enlace}'
        mail.send(msg)
    except Exception as e:
        # Loguea error de envío de correo en consola; no romper la experiencia de registro
        print("Error enviando correo:", e)

    return render_template('index.html', mensaje="Revisa tu correo para activar tu cuenta")

# Activación de cuenta: recibe token, busca usuario y cambia estado a 'activo'
@app.route('/activar/<token>')
def activar_cuenta(token):
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM usuarios WHERE token_activacion=%s", (token,))
    usuario = cur.fetchone()
    if usuario:
        cur.execute("UPDATE usuarios SET estado='activo', token_activacion=NULL WHERE id_usuario=%s",
                    (usuario['id_usuario'],))
        mysql.connection.commit()
        return "Tu cuenta ha sido activada correctamente. Ya puedes iniciar sesión."
    else:
        return "Token inválido o expirado."

# Ruta histórica para compatibilidad con templates antiguos
# Redirige al index que ya maneja el POST de login
@app.route('/acceso-login', methods=["POST"])
def acceso_login():
    return index()

# ------------------ DASHBOARDS ------------------
# Vistas protegidas por login_requerido. Cada una muestra el template correspondiente.
@app.route("/admin")
@login_requerido
def admin_dashboard():
    return render_template("admin2.html")

@app.route("/cliente")
@login_requerido
def cliente_dashboard():
    return render_template("admin.html")

@app.route("/empleado")
@login_requerido
def empleado_dashboard():
    return render_template("empleado.html")

# ------------------ PERFIL ------------------
# GET: devuelve datos del perfil del usuario logueado en formato JSON
# POST: actualiza el perfil del usuario (recibe JSON con nuevos datos)
@app.route('/perfil', methods=['GET'])
@login_requerido
def perfil():
    cur = mysql.connection.cursor()
    cur.execute("SELECT nombre, apellido, telefono, direccion, correo FROM usuarios WHERE id_usuario=%s",
                (session['id_usuario'],))
    usuario = cur.fetchone()
    return jsonify(usuario or {})

@app.route('/perfil', methods=['POST'])
@login_requerido
def actualizar_perfil():
    data = request.json
    cur = mysql.connection.cursor()
    cur.execute("""
        UPDATE usuarios 
        SET nombre=%s, apellido=%s, telefono=%s, direccion=%s, correo=%s 
        WHERE id_usuario=%s
    """, (data['nombre'], data['apellido'], data['telefono'], data['direccion'],
          data['correo'], session['id_usuario']))
    mysql.connection.commit()
    return jsonify({'mensaje': 'Perfil actualizado correctamente'})

# ------------------ BLUEPRINT-LIKE ROUTES (integradas) ------------------
# Implementación de rutas que actúan como si fueran blueprints integrados en un único archivo.
# Se crean alias para endpoints que templates antiguos podrían usar (evita errores con url_for).
# Reservas (vista sencilla que lista todas las reservas)
@app.route("/reservas")
@login_requerido
def ver_reservas_simple():
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM reservas ORDER BY fecha, hora")
    reservas = cur.fetchall()
    return render_template("todas_reservas.html", reservas=reservas)

# Registrar endpoints alternativos que templates pueden llamar
app.add_url_rule('/reservas/ver', endpoint='reservas.ver_reservas', view_func=ver_reservas_simple, methods=['GET'])
app.add_url_rule('/reservas/ver', endpoint='ver_reservas', view_func=ver_reservas_simple, methods=['GET'])

# Mesas: listar mesas ordenadas por número
@app.route("/mesas")
@login_requerido
def ver_mesas():
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM mesas ORDER BY numero ASC")
    mesas = cur.fetchall()
    return render_template("mesas.html", mesas=mesas)

# Alias para templates que esperan otro endpoint
app.add_url_rule('/mesas/ver', endpoint='mesas.mesas', view_func=ver_mesas, methods=['GET'])

# ------------------ FUNCIONES AUX: CATEGORIAS ------------------
# Función auxiliar para obtener sólo ciertas categorías importantes
def obtener_categorias():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT * FROM categorias 
        WHERE nombre_categoria IN ('Bebidas', 'Platillos', 'Adicionales', 'Entradas', 'Acompañamientos')
    """)
    return cur.fetchall()

# ------------------ INVENTARIO y CRUD ------------------
# Vista inicial admin
@app.route("/inicioadmin")
@login_requerido
def inicioadmin():
    return render_template("inicioadmin.html")

# Inventario: reúne productos, insumos, mesas y subcategorías para la vista
@app.route("/inventario")
@login_requerido
def inventario():
    cur = mysql.connection.cursor()
    # Productos con categoría (LEFT JOIN permite que no haya categoría sin fallar)
    cur.execute("""
        SELECT p.id_producto, p.nombre, p.cantidad, p.descripcion, p.precio, 
               p.imagen, c.nombre_categoria, p.cod_categoria
        FROM productos p
        LEFT JOIN categorias c ON p.cod_categoria = c.id_categoria
    """)
    productos = cur.fetchall()

    # Insumos con su subcategoría
    cur.execute("""
        SELECT i.id_insumo, i.nombre, i.cantidad, i.precio, i.fecha_vencimiento, i.lote,
               s.nombre_subcategoria, i.subcategoria_id
        FROM insumos i
        LEFT JOIN subcategorias_insumos s ON i.subcategoria_id = s.id_subcategoria
    """)
    insumos = cur.fetchall()

    # Mesas
    cur.execute("SELECT * FROM mesas")
    mesas = cur.fetchall()

    categorias = obtener_categorias()
    cur.execute("SELECT * FROM subcategorias_insumos")
    subcategorias = cur.fetchall()

    return render_template("inventario.html",
                           productos=productos,
                           insumos=insumos,
                           mesas=mesas,
                           categorias=categorias,
                           subcategorias=subcategorias)

# CRUD Productos: agregar producto (GET muestra formulario, POST procesa y guarda)
@app.route("/producto/agregar", methods=["GET", "POST"])
@login_requerido
def agregar_producto():
    if request.method == "POST":
        try:
            nombre = request.form["nombre"].strip()
            cantidad = int(request.form["cantidad"])
            descripcion = request.form["descripcion"].strip()
            precio = float(str(request.form["precio"]).replace(",", "."))
            cod_categoria = int(request.form["cod_categoria"])
            imagen = request.form.get("imagen", "").strip()
        except (ValueError, KeyError):
            return "Datos inválidos", 400

        cur = mysql.connection.cursor()
        cur.execute("""
            INSERT INTO productos (nombre, cantidad, descripcion, precio, cod_categoria, imagen)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (nombre, cantidad, descripcion, precio, cod_categoria, imagen))
        mysql.connection.commit()
        return redirect(url_for("inventario"))

    categorias = obtener_categorias()
    return render_template("editar_producto.html", producto=None, categorias=categorias)

# Editar producto: GET carga producto; POST actualiza
@app.route("/producto/editar/<int:id_producto>", methods=["GET", "POST"])
@login_requerido
def editar_producto(id_producto):
    cur = mysql.connection.cursor()
    if request.method == "POST":
        try:
            nombre = request.form["nombre"].strip()
            cantidad = int(request.form["cantidad"])
            descripcion = request.form["descripcion"].strip()
            precio = float(str(request.form["precio"]).replace(",", "."))
            cod_categoria = int(request.form["cod_categoria"])
            imagen = request.form.get("imagen", "").strip()
        except (ValueError, KeyError):
            return "Datos inválidos", 400

        cur.execute("""
            UPDATE productos 
            SET nombre=%s, cantidad=%s, descripcion=%s, precio=%s, cod_categoria=%s, imagen=%s
            WHERE id_producto=%s
        """, (nombre, cantidad, descripcion, precio, cod_categoria, imagen, id_producto))
        mysql.connection.commit()
        return redirect(url_for("inventario"))

    cur.execute("SELECT * FROM productos WHERE id_producto=%s", (id_producto,))
    producto = cur.fetchone()
    categorias = obtener_categorias()
    if not producto:
        return "Producto no encontrado", 404
    return render_template("editar_producto.html", producto=producto, categorias=categorias)

# Eliminar producto (POST para evitar CSRF por GET)
@app.route("/producto/eliminar/<int:id_producto>", methods=["POST"])
@login_requerido
def eliminar_producto(id_producto):
    cur = mysql.connection.cursor()
    cur.execute("DELETE FROM productos WHERE id_producto=%s", (id_producto,))
    mysql.connection.commit()
    return redirect(url_for("inventario"))

# CRUD Insumos: estructuras paralelas a productos (agregar, editar, eliminar)
@app.route("/insumo/agregar", methods=["GET", "POST"])
@login_requerido
def agregar_insumo():
    if request.method == "POST":
        try:
            nombre = request.form["nombre"].strip()
            cantidad = int(request.form["cantidad"])
            precio = float(request.form["precio"])
            fecha_vencimiento = request.form.get("fecha_vencimiento") or None
            lote = request.form.get("lote") or None
            subcategoria_id = int(request.form["subcategoria_id"])
        except (ValueError, KeyError):
            return "Datos inválidos", 400

        cur = mysql.connection.cursor()
        cur.execute("""
            INSERT INTO insumos (nombre, cantidad, precio, fecha_vencimiento, lote, subcategoria_id)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (nombre, cantidad, precio, fecha_vencimiento, lote, subcategoria_id))
        mysql.connection.commit()
        return redirect(url_for("inventario"))

    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM subcategorias_insumos")
    subcategorias = cur.fetchall()
    return render_template("editar_insumo.html", insumo=None, subcategorias=subcategorias)

@app.route("/insumo/editar/<int:id_insumo>", methods=["GET", "POST"])
@login_requerido
def editar_insumo(id_insumo):
    cur = mysql.connection.cursor()
    if request.method == "POST":
        try:
            nombre = request.form["nombre"].strip()
            cantidad = int(request.form["cantidad"])
            precio = float(request.form["precio"])
            fecha_vencimiento = request.form.get("fecha_vencimiento") or None
            lote = request.form.get("lote") or None
            subcategoria_id = int(request.form["subcategoria_id"])
        except (ValueError, KeyError):
            return "Datos inválidos", 400

        cur.execute("""
            UPDATE insumos 
            SET nombre=%s, cantidad=%s, precio=%s, fecha_vencimiento=%s, lote=%s, subcategoria_id=%s
            WHERE id_insumo=%s
        """, (nombre, cantidad, precio, fecha_vencimiento, lote, subcategoria_id, id_insumo))
        mysql.connection.commit()
        return redirect(url_for("inventario"))

    cur.execute("SELECT * FROM insumos WHERE id_insumo=%s", (id_insumo,))
    insumo = cur.fetchone()
    cur.execute("SELECT * FROM subcategorias_insumos")
    subcategorias = cur.fetchall()
    if not insumo:
        return "Insumo no encontrado", 404
    return render_template("editar_insumo.html", insumo=insumo, subcategorias=subcategorias)

@app.route("/insumo/eliminar/<int:id_insumo>", methods=["POST"])
@login_requerido
def eliminar_insumo(id_insumo):
    cur = mysql.connection.cursor()
    cur.execute("DELETE FROM insumos WHERE id_insumo=%s", (id_insumo,))
    mysql.connection.commit()
    return redirect(url_for("inventario"))

# ------------------ CRUD Mesas ------------------
# Agregar mesa, cambiar estado y eliminar
@app.route("/mesa/agregar", methods=["GET", "POST"])
@login_requerido
def agregar_mesa():
    if request.method == "POST":
        try:
            numero = int(request.form["numero"])
            capacidad = int(request.form["capacidad"])
        except (ValueError, KeyError):
            return "Datos inválidos", 400
        cur = mysql.connection.cursor()
        cur.execute("""
            INSERT INTO mesas (numero, capacidad, estado)
            VALUES (%s, %s, 'Disponible')
        """, (numero, capacidad))
        mysql.connection.commit()
        return redirect(url_for("inventario"))
    return render_template("editar_mesa.html", mesa=None)

@app.route("/mesa/cambiar_estado/<int:id_mesa>")
@login_requerido
def cambiar_estado(id_mesa):
    cur = mysql.connection.cursor()
    cur.execute("SELECT estado FROM mesas WHERE id_mesa=%s", (id_mesa,))
    mesa = cur.fetchone()
    if not mesa:
        return "Mesa no encontrada", 404
    nuevo_estado = "Disponible" if mesa["estado"] == "No disponible" else "No disponible"
    cur.execute("UPDATE mesas SET estado=%s WHERE id_mesa=%s", (nuevo_estado, id_mesa))
    mysql.connection.commit()
    return redirect(url_for("inventario"))

@app.route("/mesa/eliminar/<int:id_mesa>", methods=["POST"])
@login_requerido
def eliminar_mesa(id_mesa):
    cur = mysql.connection.cursor()
    cur.execute("DELETE FROM mesas WHERE id_mesa=%s", (id_mesa,))
    mysql.connection.commit()
    return redirect(url_for("inventario"))

# Confirmación de eliminación: prepara URL para el POST real de eliminación
@app.route("/confirmar_eliminacion/<string:tipo>/<int:item_id>")
@login_requerido
def confirmar_eliminacion(tipo, item_id):
    if tipo == "producto":
        url_elim = url_for("eliminar_producto", id_producto=item_id)
    elif tipo == "insumo":
        url_elim = url_for("eliminar_insumo", id_insumo=item_id)
    elif tipo == "mesa":
        url_elim = url_for("eliminar_mesa", id_mesa=item_id)
    else:
        return "Tipo no válido", 400
    return render_template("eliminar.html", tipo=tipo, item_id=item_id, url=url_elim)

# ------------------ ASIGNAR ROL / USUARIOS ------------------
# Vista para listar usuarios y asignar rol/estado via formulario POST
@app.route("/asignarol", methods=["GET", "POST"])
@login_requerido
def asignarol():
    if request.method == "POST":
        user_id = request.form["id_usuario"]
        nuevo_rol = request.form["rol"]
        nuevo_estado = request.form["estado"]
        cur = mysql.connection.cursor()
        cur.execute("""
            UPDATE usuarios 
            SET rol = %s, estado = %s 
            WHERE id_usuario = %s
        """, (nuevo_rol, nuevo_estado, user_id))
        mysql.connection.commit()
        return redirect(url_for("asignarol"))
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM usuarios")
    usuarios = cur.fetchall()
    return render_template("asignarol.html", usuarios=usuarios)

# Rutas helper para cambiar estado/rol vía URL (útiles para botones rápidos en la UI)
@app.route("/usuario/cambiar_estado/<int:id_usuario>/<string:nuevo_estado>")
@login_requerido
def cambiar_estado_usuario(id_usuario, nuevo_estado):
    cur = mysql.connection.cursor()
    cur.execute("UPDATE usuarios SET estado = %s WHERE id_usuario = %s", (nuevo_estado, id_usuario))
    mysql.connection.commit()
    return redirect(url_for("asignarol"))

@app.route("/usuario/cambiar_rol/<int:id_usuario>/<string:nuevo_rol>")
@login_requerido
def cambiar_rol_usuario(id_usuario, nuevo_rol):
    cur = mysql.connection.cursor()
    cur.execute("UPDATE usuarios SET rol = %s WHERE id_usuario = %s", (nuevo_rol, id_usuario))
    mysql.connection.commit()
    return redirect(url_for("asignarol"))

# ------------------ CONSULTAS Y REPORTES ------------------
# Consultas específicas para reservas y ventas, con filtros por estado/tipo
@app.route("/consultar_reservas")
@login_requerido
def consultar_reservas():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT id_reserva, fecha, hora, cant_personas, estado, cod_mesa, telefono, id_usuario
        FROM reservas
        WHERE estado IN ('aceptada', 'cancelada')
        ORDER BY fecha ASC, hora ASC
    """)
    reservas = cur.fetchall()
    return render_template("consultar_reservas.html", reservas=reservas)

@app.route("/consultaVentas")
@login_requerido
def consultaVentas():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'restaurante' AND p.estado IN ('entregado','cancelado')
        ORDER BY p.fecha DESC, p.hora DESC
    """)
    pedidos_restaurante = cur.fetchall()

    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'domicilio' AND p.estado IN ('entregado','cancelado')
        ORDER BY p.fecha DESC, p.hora DESC
    """)
    pedidos_domicilio = cur.fetchall()

    return render_template("consultaVentas.html",
                           pedidos_restaurante=pedidos_restaurante,
                           pedidos_domicilio=pedidos_domicilio)

# Consultas de inventario para vistas específicas
@app.route("/consulta_P")
@login_requerido
def consulta_P():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_producto, p.nombre, p.cantidad, p.descripcion, p.precio, 
               p.imagen, c.nombre_categoria
        FROM productos p
        LEFT JOIN categorias c ON p.cod_categoria = c.id_categoria
        ORDER BY p.nombre ASC
    """)
    productos = cur.fetchall()
    return render_template("consulta_P.html", productos=productos)

@app.route("/consulta_Y")
@login_requerido
def consulta_Y():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT i.id_insumo, i.nombre, i.cantidad, i.precio, i.fecha_vencimiento, i.lote,
               s.nombre_subcategoria
        FROM insumos i
        LEFT JOIN subcategorias_insumos s ON i.subcategoria_id = s.id_subcategoria
        ORDER BY i.nombre ASC
    """)
    insumos = cur.fetchall()
    return render_template("consulta_Y.html", insumos=insumos)

# ------------------ REPORTES (pantalla / pdf / excel) ------------------
# Vista que consolida distintos datos para el módulo de reportes
@app.route("/reportes")
@login_requerido
def reportes():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'restaurante'
    """)
    pedidos_restaurante = cur.fetchall()

    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'domicilio'
    """)
    pedidos_domicilio = cur.fetchall()

    cur.execute("SELECT * FROM vista_reservas_mesas")
    reservas = cur.fetchall() or []

    cur.execute("SELECT * FROM vista_insumos_stock_bajo")
    stock_bajo = cur.fetchall() or []

    return render_template("reportes.html",
                           pedidos_restaurante=pedidos_restaurante or [],
                           pedidos_domicilio=pedidos_domicilio or [],
                           reservas=reservas,
                           stock_bajo=stock_bajo)

# Genera PDF con reportes: pedidos restaurante, pedidos domicilio, reservas e inventario bajo
@app.route("/reportes/pdf")
@login_requerido
def reportes_pdf():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'restaurante'
    """)
    pedidos_restaurante = cur.fetchall()

    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'domicilio'
    """)
    pedidos_domicilio = cur.fetchall()

    cur.execute("SELECT * FROM vista_reservas_mesas")
    reservas = cur.fetchall()

    cur.execute("SELECT * FROM insumos WHERE cantidad < 5")
    inventario = cur.fetchall()

    # Construcción de PDF usando reportlab
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    elements = []
    styles = getSampleStyleSheet()

    # Pedidos restaurante
    elements.append(Paragraph("Pedidos en Restaurante", styles['Heading2']))
    data = [["ID", "Cliente", "Fecha", "Hora", "Total", "Estado"]]
    if pedidos_restaurante:
        for p in pedidos_restaurante:
            data.append([p['id_pedido'], f"{p['nombre']} {p['apellido']}", str(p['fecha']), str(p['hora']), f"${p['total']:.2f}", p['estado']])
    else:
        data.append(["-", "No hay pedidos en restaurante", "-", "-", "-", "-"])
    elements.append(Table(data))
    elements.append(Spacer(1, 12))

    # Pedidos domicilio
    elements.append(Paragraph("Pedidos a Domicilio", styles['Heading2']))
    data = [["ID", "Cliente", "Fecha", "Hora", "Total", "Estado"]]
    if pedidos_domicilio:
        for p in pedidos_domicilio:
            data.append([p['id_pedido'], f"{p['nombre']} {p['apellido']}", str(p['fecha']), str(p['hora']), f"${p['total']:.2f}", p['estado']])
    else:
        data.append(["-", "No hay pedidos a domicilio", "-", "-", "-", "-"])
    elements.append(Table(data))
    elements.append(Spacer(1, 12))

    # Reservas
    elements.append(Paragraph("Reservas", styles['Heading2']))
    data = [["ID", "Fecha", "Hora", "Personas", "Estado", "Mesa", "Capacidad"]]
    if reservas:
        for r in reservas:
            data.append([r['id_reserva'], str(r['fecha']), str(r['hora']), r['cant_personas'], r['estado'], r.get('mesa'), r.get('capacidad')])
    else:
        data.append(["-", "No hay reservas registradas", "-", "-", "-", "-", "-"])
    elements.append(Table(data))
    elements.append(Spacer(1, 12))

    # Inventario bajo
    elements.append(Paragraph("Inventario Bajo", styles['Heading2']))
    data = [["ID Insumo", "Nombre", "Cantidad", "Precio"]]
    if inventario:
        for i in inventario:
            data.append([i['id_insumo'], i['nombre'], i['cantidad'], f"${i['precio']:.2f}"])
    else:
        data.append(["-", "No hay insumos con stock bajo", "-", "-"])
    elements.append(Table(data))

    doc.build(elements)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name="reporte_general.pdf", mimetype="application/pdf")

# Genera Excel con reportes análogos al PDF
@app.route("/reportes/excel")
@login_requerido
def reportes_excel():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'restaurante'
    """)
    pedidos_restaurante = cur.fetchall()

    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'domicilio'
    """)
    pedidos_domicilio = cur.fetchall()

    cur.execute("SELECT * FROM vista_reservas_mesas")
    reservas = cur.fetchall()

    cur.execute("SELECT * FROM insumos WHERE cantidad < 5")
    inventario = cur.fetchall()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Pedidos Restaurante"
    ws.append(["ID", "Cliente", "Fecha", "Hora", "Total", "Estado"])
    if pedidos_restaurante:
        for p in pedidos_restaurante:
            ws.append([p['id_pedido'], f"{p['nombre']} {p['apellido']}", str(p['fecha']), str(p['hora']), p['total'], p['estado']])
    else:
        ws.append(["-", "No hay pedidos en restaurante", "-", "-", "-", "-"])

    ws = wb.create_sheet("Pedidos Domicilio")
    ws.append(["ID", "Cliente", "Fecha", "Hora", "Total", "Estado"])
    if pedidos_domicilio:
        for p in pedidos_domicilio:
            ws.append([p['id_pedido'], f"{p['nombre']} {p['apellido']}", str(p['fecha']), str(p['hora']), p['total'], p['estado']])
    else:
        ws.append(["-", "No hay pedidos a domicilio", "-", "-", "-", "-"])

    ws = wb.create_sheet("Reservas")
    ws.append(["ID Reserva", "Fecha", "Hora", "Personas", "Estado", "Mesa", "Capacidad"])
    if reservas:
        for r in reservas:
            ws.append([r['id_reserva'], str(r['fecha']), str(r['hora']), r['cant_personas'], r['estado'], r.get('mesa'), r.get('capacidad')])
    else:
        ws.append(["-", "No hay reservas registradas", "-", "-", "-", "-", "-"])

    ws = wb.create_sheet("Inventario Bajo")
    ws.append(["ID Insumo", "Nombre", "Cantidad", "Precio"])
    if inventario:
        for i in inventario:
            ws.append([i['id_insumo'], i['nombre'], i['cantidad'], i['precio']])
    else:
        ws.append(["-", "No hay insumos con stock bajo", "-", "-"])

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name="reporte_general.xlsx", mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ------------------ ADMIN: PEDIDOS ------------------
# Vista de pedidos para administrador y función para cambiar estado
@app.route("/admin/pedidos")
@login_requerido
def admin_pedidos():
    if session.get("rol") != "administrador":
        flash("Acceso denegado", "danger")
        return redirect(url_for("index"))

    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado, p.tipo_entrega, p.cod_mesa
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        ORDER BY p.fecha DESC, p.hora DESC
    """)
    pedidos = cur.fetchall()

    return render_template("admin_pedidos.html", pedidos=pedidos)

@app.route("/admin/pedidos/cambiar_estado/<int:id_pedido>/<string:nuevo_estado>")
@login_requerido
def cambiar_estado_pedido(id_pedido, nuevo_estado):
    if session.get("rol") != "administrador":
        flash("Acceso denegado", "danger")
        return redirect(url_for("index"))

    cur = mysql.connection.cursor()
    cur.execute("UPDATE pedidos SET estado=%s WHERE id_pedido=%s", (nuevo_estado, id_pedido))
    mysql.connection.commit()
    flash(f"Estado del pedido {id_pedido} cambiado a {nuevo_estado}", "success")
    return redirect(url_for("admin_pedidos"))

# ------------------ RUTAS CLIENTE ------------------
# Cliente puede reservar, ver productos y usar carrito/pedidos
@app.route("/cliente/reservar", methods=["GET", "POST"])
@login_requerido
def cliente_reservar():
    if request.method == "POST":
        fecha = request.form["fecha"]
        hora = request.form["hora"]
        cant_personas = int(request.form["cant_personas"])
        id_mesa = int(request.form["id_mesa"])
        telefono = request.form["telefono"]

        cur = mysql.connection.cursor()
        cur.execute("""
            INSERT INTO reservas (fecha, hora, cant_personas, estado, cod_mesa, telefono, id_usuario)
            VALUES (%s, %s, %s, 'pendiente', %s, %s, %s)
        """, (fecha, hora, cant_personas, id_mesa, telefono, session["id_usuario"]))
        mysql.connection.commit()

        flash("Reserva registrada correctamente. Espera confirmación.", "success")
        return redirect(url_for("cliente_dashboard"))

    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM mesas WHERE estado='Disponible'")
    mesas = cur.fetchall()
    return render_template("cliente_reservar.html", mesas=mesas)

# Mostrar productos disponibles al cliente
@app.route("/cliente/productos")
@login_requerido
def cliente_productos():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_producto, p.nombre, p.descripcion, p.precio, p.imagen, c.nombre_categoria
        FROM productos p
        LEFT JOIN categorias c ON p.cod_categoria = c.id_categoria
        ORDER BY p.nombre ASC
    """)
    productos = cur.fetchall()
    return render_template("cliente_productos.html", productos=productos)

# Agregar producto al carrito guardado en sesión
@app.route("/carrito/agregar/<int:id_producto>", methods=["POST"])
@login_requerido
def agregar_carrito(id_producto):
    cantidad = int(request.form.get("cantidad", 1))
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM productos WHERE id_producto=%s", (id_producto,))
    producto = cur.fetchone()
    if not producto:
        return "Producto no encontrado", 404

    if "carrito" not in session:
        session["carrito"] = []

    carrito = session["carrito"]
    for item in carrito:
        if item["id_producto"] == id_producto:
            item["cantidad"] += cantidad
            break
    else:
        carrito.append({
            "id_producto": id_producto,
            "nombre": producto["nombre"],
            "precio": producto["precio"],
            "cantidad": cantidad
        })

    session["carrito"] = carrito
    flash("Producto agregado al carrito", "success")
    return redirect(url_for("cliente_productos"))

# Mostrar carrito (incluye total y mesas disponibles para seleccionar si aplica)
@app.route("/carrito", endpoint="cliente_carrito")
@login_requerido
def ver_carrito():
    carrito = session.get("carrito", [])
    total = sum(item["precio"] * item["cantidad"] for item in carrito)

    # ✅ Traer mesas disponibles de la base de datos
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM mesas WHERE estado='Disponible'")
    mesas = cur.fetchall()

    return render_template("cliente_carrito.html", carrito=carrito, total=total, mesas=mesas)

# Confirmar pedido: crea pedido, detalle y limpia carrito de la sesión
@app.route("/pedido/confirmar", methods=["POST"])
@login_requerido
def hacer_pedido():
    carrito = session.get("carrito", [])
    if not carrito:
        flash("El carrito está vacío", "warning")
        return redirect(url_for("cliente_productos"))

    total = sum(item["precio"] * item["cantidad"] for item in carrito)

    tipo_entrega = request.form.get("tipo_entrega", "mesa")
    metodo_pago = request.form.get("metodo_pago", "efectivo")
    cod_mesa = request.form.get("cod_mesa") if tipo_entrega == "mesa" else None

    cur = mysql.connection.cursor()
    cur.execute("""
        INSERT INTO pedidos (cod_usuario, fecha, hora, total, estado, tipo_entrega, metodo_pago, cod_mesa)
        VALUES (%s, CURDATE(), CURTIME(), %s, 'pendiente', %s, %s, %s)
    """, (session["id_usuario"], total, tipo_entrega, metodo_pago, cod_mesa))
    id_pedido = cur.lastrowid

    for item in carrito:
        cur.execute("""
            INSERT INTO detalle_pedido (cod_pedido, cod_producto, cantidad, precio_unitario)
            VALUES (%s, %s, %s, %s)
        """, (id_pedido, item["id_producto"], item["cantidad"], item["precio"]))

    mysql.connection.commit()
    session.pop("carrito", None)

    flash("Pedido registrado correctamente", "success")
    return redirect(url_for("cliente_dashboard"))

# ✅ ELIMINAR PRODUCTO DEL CARRITO
@app.route("/carrito/eliminar/<int:id_producto>")
@login_requerido
def eliminar_carrito(id_producto):
    carrito = session.get("carrito", [])
    nuevo_carrito = [item for item in carrito if item["id_producto"] != id_producto]
    session["carrito"] = nuevo_carrito
    flash("Producto eliminado del carrito", "success")
    return redirect(url_for("cliente_carrito"))

# ------------------ LOGOUT ------------------
# Limpia la sesión completamente
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ------------------ RUN ------------------
# Ejecuta la app en modo debug (útil durante desarrollo)
if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000, threaded=True)
