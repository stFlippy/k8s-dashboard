"""Account vault settings; clusters bind to a record, never duplicate its secret."""
from PyQt5 import sip
from PyQt5.QtCore import QEasingCurve, QSize, Qt, QTimer, QVariantAnimation, pyqtSignal
from PyQt5.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QToolButton, QTreeWidgetItem, QVBoxLayout, QWidget)
from .secret_dialog import SecretDialog
from .widgets import AppComboBox
from .connection_settings import RowMenuHost


class InlineStatusLabel(QLabel):
    contentChanged = pyqtSignal()

    def setText(self, value):
        super().setText(value)
        self.setVisible(bool(value))
        self.contentChanged.emit()


class ClusterDialog(SecretDialog):
    connection_checked = pyqtSignal(str)

    def __init__(self, parent, store, app_dir, cluster=None, *, open_accounts=None):
        from .connection_presentation import TimeZonePicker
        super().__init__(parent)
        self.store, self.app_dir, self.cluster = store, app_dir, cluster
        self.busy = False
        self.setWindowTitle('Кластер — Quaber')
        self.resize(620, 370)
        box = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit((cluster or {}).get('name', ''))
        self.server = QLineEdit((cluster or {}).get('server', ''))
        self.account = AppComboBox()
        self.account.setObjectName('clusterAccount')
        self.reload_accounts((cluster or {}).get('accountId'))
        account_row = QHBoxLayout()
        account_row.addWidget(self.account, 1)
        manage = QPushButton('Учётные записи…')
        def accounts():
            selected = self.account.currentData()
            if open_accounts is not None:
                open_accounts()
            else:
                show_accounts(self, store)
            self.reload_accounts(selected)
        manage.clicked.connect(accounts)
        account_row.addWidget(manage)
        self.controller_timezone = TimeZonePicker((cluster or {}).get('controllerTimeZone', ''))
        self.communal_cluster = QCheckBox('Коммунальный кластер')
        self.communal_cluster.setObjectName('communalCluster')
        self.communal_cluster.setChecked(bool((cluster or {}).get('communalCluster')))
        self.communal_cluster.setToolTip('Запрашивать ресурсы отдельно в каждом namespace вместо общего запроса по всему кластеру.')
        self.kubectl_path = QLineEdit(store.preferences().get('kubectl_path', ''))
        self.kubectl_path.setPlaceholderText('Автоматически из PATH')
        for title, field in (('Имя', self.name), ('API server', self.server), ('Учётная запись', account_row)):
            form.addRow(title, field)
        form.addRow('Часовой пояс', self.controller_timezone)
        form.addRow('', self.communal_cluster)
        self.form_widget = QWidget(self)
        self.form_widget.setLayout(form)
        box.addWidget(self.form_widget)
        self.status = InlineStatusLabel()
        self.status.setWordWrap(True)
        self.status.hide()
        box.addWidget(self.status)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.test_button = self.buttons.addButton('Проверить', QDialogButtonBox.ActionRole)
        self.test_button.clicked.connect(lambda: self.connect_cluster(False))
        self.buttons.accepted.connect(lambda: self.connect_cluster(True))
        self.buttons.rejected.connect(self.reject)
        box.addWidget(self.buttons)

    def _clear_secrets(self):
        pass  # Credentials belong only to the account vault.

    def reload_accounts(self, selected=None):
        self.account.clear()
        if (self.cluster or {}).get('authMode') == 'kubeconfig':
            self.account.addItem('Импортированный kubeconfig', None)
        for account in self.store.accounts():
            self.account.addItem(f"{account['name']} · {account['username']}", account['id'])
        if selected:
            self.account.setCurrentIndex(self.account.findData(selected))

    def choose_kubectl(self):
        from PyQt5.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(self, 'Выберите kubectl', str(self.app_dir), 'Все файлы (*)')
        if path: self.kubectl_path.setText(path)
        return bool(path)

    def connect_cluster(self, save):
        if self.busy: return
        from .ui import locate_kubectl, login, test_connection
        from .storage import validate_server
        from .auth_queue import serialized_login, clear_rejection
        from .authorization import AuthorizationRequired
        existing = self.cluster
        aid = self.account.currentData()
        account = next((a for a in self.store.accounts() if a['id'] == aid), None)
        try:
            if account is None and (existing or {}).get('authMode') != 'kubeconfig':
                raise ValueError('Создайте и выберите учётную запись.')
            server = validate_server(self.server.text().strip())
            name = self.name.text().strip() or self.name.placeholderText()
            if not name or len(name) > 80 or any(ord(c) < 32 for c in name):
                raise ValueError('Укажите имя кластера от 1 до 80 символов.')
            zone = self.store._validate_controller_timezone(self.controller_timezone.text())
            communal = self.communal_cluster.isChecked()
            password = self.store.account_password(aid) if aid else ''
            try:
                executable = locate_kubectl(self.app_dir, self.kubectl_path.text())
            except FileNotFoundError:
                if not self.choose_kubectl(): return
                executable = locate_kubectl(self.app_dir, self.kubectl_path.text())
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))
            return
        preferences = self.store.preferences()
        preferences['kubectl_path'] = str(executable) if self.kubectl_path.text().strip() else ''
        self.store.save_preferences(preferences)
        if hasattr(self.parent(), 'preferences'):
            self.parent().preferences['kubectl_path'] = preferences['kubectl_path']
        username = account['username'] if account else existing['username']
        subject = dict(accountId=aid, username=username, server=server)
        reusable = bool(existing and existing.get('encryptedKubeconfig') and existing['server'] == server
                        and existing.get('accountId') == aid and not self.store.login_required(existing))
        clear_rejection(self.store, subject)
        self.busy = True
        self.buttons.setEnabled(False)
        self.form_widget.setEnabled(False)
        self.status.setText('Проверка подключения…')
        def perform_work():
            config = None
            try:
                if not reusable:
                    if not password: raise ValueError('Введите пароль в настройках учётной записи.')
                    config = serialized_login(self.store, subject, password,
                                              lambda: login(executable, server, username, password))
                if account != next((a for a in self.store.accounts() if a['id'] == aid), None):
                    raise ValueError('Учётная запись изменена во время входа.')
                options = {'transport_mode': 'https'} if self.store.preferences().get('api_transport') == 'https' else {}
                if existing is None:
                    test_connection(executable, self.store, server, config, verify_identity=True, **options)
            except (ValueError, RuntimeError, OSError, AuthorizationRequired):
                if not save: raise
                return self.store.put_cluster(name, server, username, None, False, (existing or {}).get('id'),
                    expected=existing, controller_timezone=zone, unverified=True, account_id=aid,
                    communal_cluster=communal)
            if save:
                return self.store.put_cluster(name, server, username, config,
                    existing.get('enabled', True) if existing else True, (existing or {}).get('id'),
                    expected=existing, controller_timezone=zone, account_id=aid,
                    communal_cluster=communal)
            options = {'transport_mode': 'https'} if self.store.preferences().get('api_transport') == 'https' else {}
            return f"Подключение установлено, namespaces: {test_connection(executable, self.store, server, config or self.store.decrypt(existing['encryptedKubeconfig']), **options)}."
        def work():
            from .auth_queue import connection_lock
            with connection_lock(self.store, (existing or {}).get("id", server)):
                return perform_work()
        def finish():
            self.busy = False
            self.buttons.setEnabled(True)
            self.form_widget.setEnabled(True)
        def done(value):
            finish()
            if save: self.accept()
            else:
                self.status.setText(str(value))
                if existing and server == existing['server'] and aid == existing.get('accountId'):
                    self.connection_checked.emit(existing['id'])
        def failed(message):
            finish()
            self.status.setText(message)
        self.parent().background.submit(work, done, failed, monitor=False)


class AccountDialog(SecretDialog):
    def __init__(self, parent, store, account=None):
        super().__init__(parent)
        self.busy = False
        self.store, self.account = store, account
        self.setWindowTitle('Учётная запись')
        self.resize(480, 260)
        box = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit((account or {}).get('name', ''))
        self.username = QLineEdit((account or {}).get('username', ''))
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText('Оставьте пустым, чтобы сохранить текущий пароль' if account else 'Пароль')
        self.remember = QCheckBox('Сохранить пароль на этой машине')
        self.remember.setChecked(bool((account or {}).get('encryptedPassword')))
        for title, field in (('Название', self.name), ('Логин', self.username), ('Пароль', self.password), ('', self.remember)):
            form.addRow(title, field)
        self.form_widget = QWidget(self)
        self.form_widget.setLayout(form)
        box.addWidget(self.form_widget)
        self.note = QLabel('Без сохранения пароль доступен до закрытия приложения. Смена логина отключит связанные подключения до нового входа.')
        self.note.setWordWrap(True)
        box.addWidget(self.note)
        self.status = InlineStatusLabel()
        self.status.setWordWrap(True)
        self.status.hide()
        box.addWidget(self.status)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)
        box.addWidget(self.buttons)

    def save(self):
        try:
            self.store.put_account(self.name.text(), self.username.text(), self.password.text() or None,
                                   account_id=(self.account or {}).get('id'), expected=self.account,
                                   remember_password=self.remember.isChecked())
        except (OSError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        self._clear_secrets()
        self.accept()


def accounts_page(parent, store, changed=lambda: None):
    from .ui import item, confirm, error
    from .connection_settings import ConnectionEditorHost, ConnectionList
    page = QWidget(parent)
    page.setObjectName('settingsAccounts')
    box = QVBoxLayout(page)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(8)
    table = ConnectionList()
    table.setObjectName('accountsTable')
    table.setAlternatingRowColors(False)
    table.setRootIsDecorated(True)
    table.setItemsExpandable(True)
    table.setExpandsOnDoubleClick(False)
    table.setIndentation(18)
    table.setColumnCount(5)
    table.setHorizontalHeaderLabels(['Название', 'Логин', 'Пароль сохранён', 'Кластеров', ''])
    table.enable_text_copy({1: 'логин'})
    table.setEditTriggers(table.EditTrigger.NoEditTriggers)
    table.header().setStretchLastSection(False)
    table.header().setMinimumSectionSize(24)
    table.setMinimumHeight(160)
    box.addWidget(table, 1)
    accounts = []
    drafts = []
    editors = {}
    animations = {}
    pending_open = [None]

    def row_menu(account, draft):
        holder = RowMenuHost(table)
        button = QToolButton(holder)
        button.setObjectName('clusterRowMenu')
        button.setText('⋮')
        button.setToolTip(f"Действия с учётной записью {account['name']}")
        button.setPopupMode(QToolButton.InstantPopup)
        button.setFixedSize(24, 32)
        menu = QMenu(button)
        menu.addAction('Настроить', lambda: edit(account))
        menu.addSeparator()
        menu.addAction('Удалить черновик' if draft else 'Удалить учётную запись…',
                       lambda: remove(account))
        button.setMenu(menu)
        button.move((holder.width() - button.width()) // 2,
                    (holder.height() - button.height()) // 2)
        return holder

    def populate():
        nonlocal accounts
        pending_open[0] = None
        for animation in animations.values():
            animation.stop()
            animation.deleteLater()
        animations.clear()
        for editor in editors.values():
            editor.deleteLater()
        editors.clear()
        accounts = store.accounts()
        clusters = store.clusters()
        blocked = table.blockSignals(True)
        table.clear()
        table.setRowCount(len(accounts) + len(drafts))
        for row, account in enumerate([*accounts, *drafts]):
            draft = account in drafts
            for col, value in enumerate((account['name'], account.get('username', ''),
                                         'Нет' if draft else 'Да' if account.get('encryptedPassword') else 'Нет',
                                         0 if draft else sum(c.get('accountId') == account['id'] for c in clusters))):
                table.setItem(row, col, item(value))
            entry = table.topLevelItem(row)
            entry.setData(0, Qt.UserRole, account['id'])
            child = QTreeWidgetItem(entry)
            child.setFirstColumnSpanned(True)
            child.setFlags(Qt.ItemIsEnabled)
            table.setItemWidget(entry, 4, row_menu(account, draft))
        table.resizeColumnsToContents()
        table.setColumnWidth(4, 38)
        table.header().setSectionResizeMode(3, table.header().Stretch)
        table.clearSelection()
        table.setCurrentItem(None)
        table.blockSignals(blocked)

    def edit(account=None):
        if account is None:
            number = 1
            used = {a['name'].casefold() for a in [*accounts, *drafts]}
            while f'account_{number}' in used:
                number += 1
            account = {'id': f'draft-account-{number}', 'name': f'account_{number}', 'username': ''}
            drafts.append(account)
            populate()
        entry = next((table.topLevelItem(row) for row in range(table.rowCount())
                      if table.topLevelItem(row).data(0, Qt.UserRole) == account['id']), None)
        if entry is not None:
            open_editor(entry)
            table.scrollToItem(entry)

    def remove(account):
        if account in drafts:
            drafts.remove(account)
            populate()
            return
        if confirm(parent, 'Удалить учётную запись', account['name']):
            try:
                store.delete_account(account['id'])
            except (OSError, ValueError) as exc:
                error(parent, str(exc))
                return
            populate()
            changed()

    def animate(entry, start, end, collapse=False, after=None):
        aid = entry.data(0, Qt.UserRole)
        old = animations.pop(aid, None)
        if old is not None:
            old.stop()
            old.deleteLater()
        child = entry.child(0)
        host = table.itemWidget(child, 0)
        animation = QVariantAnimation(page)
        animation.setDuration(170)
        animation.setEasingCurve(QEasingCurve.InOutCubic)
        animation.setStartValue(start)
        animation.setEndValue(end)
        def frame(height):
            host.setMaximumHeight(height)
            host.resize(host.width(), height)
            child.setSizeHint(0, QSize(0, height + 20))
            table.doItemsLayout()
        animation.valueChanged.connect(frame)
        def finished():
            if animations.get(aid) is animation:
                animations.pop(aid, None)
                if collapse:
                    table.collapseItem(entry)
                    if after is not None:
                        after()
                else:
                    host.setMaximumHeight(end)
            animation.deleteLater()
        animation.finished.connect(finished)
        animations[aid] = animation
        animation.start()

    def expand_editor(entry):
        aid = entry.data(0, Qt.UserRole)
        if aid in editors:
            host = table.itemWidget(entry.child(0), 0)
            if host is not None:
                animate(entry, 0, host.natural_height)
            return
        account = next((a for a in accounts if a['id'] == aid), None)
        draft = next((d for d in drafts if d['id'] == aid), None)
        if account is None and draft is None:
            return
        editor = AccountDialog(parent, store, account)
        if draft:
            editor.name.setPlaceholderText(draft['name'])
            editor.name.setText(draft.get('entered_name', ''))
            editor.username.setText(draft.get('username', ''))
            def remember(*_):
                draft.update(entered_name=editor.name.text(), username=editor.username.text())
                entry.setText(0, editor.name.text().strip() or draft['name'])
                entry.setText(1, editor.username.text())
            editor.name.textChanged.connect(remember)
            editor.username.textChanged.connect(remember)
        host = ConnectionEditorHost(table)
        layout = QVBoxLayout(host.content)
        layout.setContentsMargins(24, 8, 16, 8)
        layout.setSpacing(6)
        for widget in (editor.form_widget, editor.note, editor.status, editor.buttons):
            layout.addWidget(widget)
            widget.setVisible(widget is not editor.status or bool(editor.status.text()))
        layout.activate()
        host.setMaximumHeight(0)
        child = entry.child(0)
        table.setItemWidget(child, 0, host)
        host.natural_height = host.measured_height()
        host.content.setFixedHeight(host.natural_height)
        host.content.show()
        child.setSizeHint(0, QSize(0, 0))
        editors[aid] = editor
        animate(entry, 0, host.natural_height)
        def resize_for_status():
            if editors.get(aid) is not editor or sip.isdeleted(host) or sip.isdeleted(table):
                return
            target = host.measured_height()
            if target == host.natural_height:
                return
            host.natural_height = target
            host.content.setFixedHeight(target)
            if entry.isExpanded():
                animate(entry, host.height(), target)
        editor.status.contentChanged.connect(lambda: QTimer.singleShot(0, resize_for_status))
        host.widthChanged.connect(lambda: QTimer.singleShot(0, resize_for_status))
        QTimer.singleShot(0, resize_for_status)
        def saved():
            if draft:
                drafts.remove(draft)
            populate()
            changed()
        editor.accepted.connect(saved)
        def canceled():
            animation = animations.pop(aid, None)
            if animation is not None:
                animation.stop()
                animation.deleteLater()
            table.collapseItem(entry)
            table.removeItemWidget(child, 0)
            editors.pop(aid, None)
            editor.deleteLater()
        editor.rejected.connect(canceled)

    def close_editor(entry, after=None):
        host = table.itemWidget(entry.child(0), 0)
        if host is None:
            table.collapseItem(entry)
            if after is not None:
                after()
        else:
            animate(entry, host.height(), 0, collapse=True, after=after)

    def open_editor(entry):
        pending_open[0] = entry
        other = next((table.topLevelItem(row) for row in range(table.rowCount())
                      if table.topLevelItem(row) is not entry and table.topLevelItem(row).isExpanded()), None)
        if other is None:
            table.expandItem(entry)
            return
        def open_after_close():
            if pending_open[0] is entry:
                table.expandItem(entry)
        close_editor(other, open_after_close)

    def toggle_editor(entry):
        if entry.isExpanded():
            pending_open[0] = None
            close_editor(entry)
        else:
            open_editor(entry)

    table.itemExpanded.connect(expand_editor)
    table.branchActivated.connect(toggle_editor)
    footer = QHBoxLayout()
    footer.setContentsMargins(0, 4, 0, 0)
    add = QPushButton('Добавить учётную запись')
    add.setObjectName('addAccount')
    add.clicked.connect(lambda: edit())
    footer.addWidget(add)
    footer.addStretch()
    box.addLayout(footer)
    populate()
    page.reload = lambda: populate() if not editors else None
    return page


def show_accounts(parent, store):
    from .ui import run_dialog
    dialog = QDialog(parent)
    dialog.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
    dialog.setWindowTitle('Учётные записи')
    dialog.resize(760, 400)
    box = QVBoxLayout(dialog)
    box.addWidget(accounts_page(dialog, store))
    run_dialog(dialog)
