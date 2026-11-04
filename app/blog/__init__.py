import os
from flask import Flask, render_template  
from . import posts, search, comments, auth, db, account, reset, api, previews, exports, tickets, admin
from .security import csrf_token

def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    
    app.config.from_mapping(
        DATABASE=os.path.join(app.instance_path, "blog.sqlite"),
        SESSION_COOKIE_SAMESITE="Lax",
        BASE_URL="http://127.0.0.1:5000",
    )

    # For testing purposes
    if test_config is None:
        app.config.from_pyfile("config.py")
    else:
        app.config.from_mapping(test_config)

    #Make directories
    os.makedirs(app.instance_path, exist_ok=True)

    #Initialize database
    db.init_app(app)

    #Make csrf_token available in templates
    app.jinja_env.globals["csrf_token"] = csrf_token

    #Blueprint registration
    app.register_blueprint(auth.bp)
    app.register_blueprint(posts.bp)
    app.register_blueprint(search.bp)
    app.register_blueprint(comments.bp)
    app.register_blueprint(account.bp)
    app.register_blueprint(reset.bp)
    app.register_blueprint(api.bp)
    app.register_blueprint(previews.bp)
    app.register_blueprint(exports.bp)
    app.register_blueprint(tickets.bp)
    app.register_blueprint(admin.bp)
    # Index route
    @app.route("/")
    def index():
        return posts.home()

    return app