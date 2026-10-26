import os
from flask import Flask, render_template
from . import posts, search



def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.register_blueprint(posts.bp)


    app.register_blueprint(search.bp)
    

    app.config.from_mapping(
        DATABASE=os.path.join(app.instance_path, "blog.sqlite"),
        SESSION_COOKIE_SAMESITE="Lax",
    )

    if test_config is None:
        app.config.from_pyfile("config.py")
    else:
        app.config.from_mapping(test_config)

    os.makedirs(app.instance_path, exist_ok=True)

    from . import db
    db.init_app(app)

    #Make csrf_token available in templates
    from .security import csrf_token
    app.jinja_env.globals["csrf_token"] = csrf_token

    from . import auth
    app.register_blueprint(auth.bp)

    @app.route("/")
    def index():
        return render_template("index.html")

    return app