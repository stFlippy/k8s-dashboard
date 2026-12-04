"""Feature controller extracted from the desktop shell."""
from __future__ import annotations

from PyQt5 import sip
from PyQt5.QtCore import QEasingCurve, QPoint, QSize, Qt, QVariantAnimation, pyqtSignal
from PyQt5.QtGui import QColor, QPen
from PyQt5.QtWidgets import QMenu, QToolButton, QTreeWidgetItem, QWidget

from .resource_list import ResourceList


class ConnectionList(ResourceList):
    """Compact connection rows with a hoverable, keyboard accessible chevron."""

    branchActivated = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hovered_branch = None
        self._highlight_ids = set()
        self._highlight_level = 0.0
        self.viewport().setMouseTracking(True)

    def _branch_item(self, position):
        item = self.itemAt(position)
        if item is None or item.parent() is not None or not item.childCount():
            return None
        rect = self.visualItemRect(item)
        # The branch occupies the indentation immediately before column zero.
        return item if rect.left() - self.indentation() <= position.x() < rect.left() + 4 else None

    def mouseMoveEvent(self, event):
        item = self._branch_item(event.pos())
        if item is not self._hovered_branch:
            old = self._hovered_branch
            self._hovered_branch = item
            if old is not None:
                self.viewport().update(self.visualItemRect(old))
            if item is not None:
                self.viewport().update(self.visualItemRect(item))
        self.viewport().setCursor(Qt.PointingHandCursor if item else Qt.ArrowCursor)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hovered_branch is not None:
            self.viewport().update(self.visualItemRect(self._hovered_branch))
            self._hovered_branch = None
        self.viewport().unsetCursor()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        item = self.itemAt(event.pos()) if event.button() == Qt.LeftButton else None
        if item is not None and item.parent() is None:
            self.setCurrentItem(item)
            self.branchActivated.emit(item)
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        item = self.currentItem()
        if (item is not None and item.parent() is None and item.childCount()
                and event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter,
                                    Qt.Key_Left, Qt.Key_Right)):
            if event.key() not in (Qt.Key_Left, Qt.Key_Right) or item.isExpanded() == (event.key() == Qt.Key_Left):
                self.branchActivated.emit(item)
            event.accept()
            return
        super().keyPressEvent(event)

    def drawBranches(self, painter, rect, index):
        item = self.itemFromIndex(index)
        if item is None or item.parent() is not None or not item.childCount():
            return
        if item.data(0, Qt.ItemDataRole.UserRole) in self._highlight_ids:
            painter.fillRect(rect, self._highlight_tint())
        light = getattr(getattr(self.window(), 'controller', None), 'preferences', {}).get('theme') == 'light'
        if item.isSelected():
            painter.fillRect(rect, QColor('#005FB8' if light else '#264F78'))
        hovered = item is self._hovered_branch
        color = self.palette().highlightedText().color() if item.isSelected() else self.palette().text().color()
        if not hovered and not item.isSelected():
            color.setAlpha(165)
        painter.save()
        painter.setRenderHint(painter.Antialiasing)
        painter.setPen(QPen(color, 1.6 if hovered else 1.35))
        x, y = rect.right() - 10, rect.center().y()
        if item.isExpanded():
            painter.drawLine(QPoint(x - 4, y - 2), QPoint(x, y + 2))
            painter.drawLine(QPoint(x, y + 2), QPoint(x + 4, y - 2))
        else:
            painter.drawLine(QPoint(x - 2, y - 4), QPoint(x + 2, y))
            painter.drawLine(QPoint(x + 2, y), QPoint(x - 2, y + 4))
        painter.restore()

    def _highlight_tint(self):
        from .themes import write_background
        light = getattr(getattr(self.window(), 'controller', None), 'preferences', {}).get('theme') == 'light'
        tint = QColor(write_background(light))
        tint.setAlpha(35 + round(110 * self._highlight_level))
        return tint

    def drawRow(self, painter, option, index):
        entry = self.itemFromIndex(index)
        if entry.parent() is not None:
            # The child has no text: its editor widget paints the entire form.
            # Painting the item itself leaves a selection/hover-colored frame.
            return
        super().drawRow(painter, option, index)
        if entry.data(0, Qt.ItemDataRole.UserRole) in self._highlight_ids:
            painter.fillRect(option.rect, self._highlight_tint())


class RowMenuHost(QWidget):
    """Keep the action button centered as the table adjusts row height."""

    def resizeEvent(self, event):
        super().resizeEvent(event)
        button = self.findChild(QToolButton)
        if button is not None:
            button.move((self.width() - button.width()) // 2,
                        (self.height() - button.height()) // 2)


class ConnectionEditorHost(QWidget):
    """Reveal a fixed-layout form without squeezing its controls mid-animation."""

    widthChanged = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('clusterInlineEditor')
        self.content = QWidget(self)
        self.content.setObjectName('clusterInlineContent')
        self.natural_height = 0

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.content.setGeometry(0, 0, self.width(), self.natural_height)
        if event.oldSize().width() != event.size().width():
            self.widthChanged.emit()

    def measured_height(self):
        layout = self.content.layout()
        layout.invalidate()
        layout.activate()
        width = max(1, self.width())
        return max(1, layout.heightForWidth(width) if layout.hasHeightForWidth() else layout.sizeHint().height())


class ConnectionSettings:
    def __init__(self, view, *, highlight_cluster_ids=()):
        self.view = view
        self.highlight_cluster_ids = tuple(highlight_cluster_ids)

    def show(self):
        _ui_view = self.view
        from .ui import ClusterDialog, PanelBackground, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget, Qt, TextDialog, confirm, error, item, locate_kubectl, run_dialog
        from .settings_shell import SettingsDialog
        dialog = SettingsDialog(_ui_view)
        cluster_area = QWidget()
        cluster_area.setObjectName('settingsClusters')
        cluster_layout = QVBoxLayout(cluster_area)
        cluster_layout.setContentsMargins(0, 0, 0, 0)
        cluster_layout.setSpacing(8)
        general = QWidget()
        general.setObjectName('settingsGeneral')
        general_form = QFormLayout(general)
        general_form.setContentsMargins(0, 0, 0, 0)
        general_form.setVerticalSpacing(16)
        general_form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        from .accounts_ui import accounts_page
        editors = {}
        animations = {}
        pending_open = [None]
        drafts = _ui_view.preferences.get('cluster_drafts', [])
        drafts = [d for d in drafts if isinstance(d, dict) and isinstance(d.get('name'), str) and isinstance(d.get('id'), str)] if isinstance(drafts, list) else []
        def save_drafts():
            _ui_view.preferences['cluster_drafts'] = drafts
            _ui_view._save_preferences()
        def accounts_changed():
            _ui_view.set_read_only(True)
            if editors:
                for editor in editors.values():
                    editor.reload_accounts(editor.account.currentData())
            else: populate()
            _ui_view.refresh()
        from .monitoring import idle_minutes
        idle = QComboBox()
        idle.setObjectName('monitoringIdleMinutes')
        for minutes in range(10, 121, 5):
            idle.addItem(f'{minutes} мин', minutes)
        value = idle_minutes(_ui_view.preferences.get('monitoring_idle_minutes'))
        idle.setCurrentIndex(idle.findData(min(120, max(10, ((value + 2) // 5) * 5))))
        idle.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        idle.setToolTip('При отсутствии действий в Quaber. Для продолжения нажмите Reconnect.')

        def set_idle(value):
            _ui_view.preferences['monitoring_idle_minutes'] = value
            _ui_view.monitoring.set_idle_minutes(value)
            _ui_view._save_preferences()
        idle.currentIndexChanged.connect(lambda _: set_idle(idle.currentData()))
        if idle.currentData() != value:
            set_idle(idle.currentData())
        general_form.addRow('Автопауза при бездействии', idle)
        from PyQt5.QtWidgets import QSpinBox
        from .cluster_workers import configure_cluster_threads
        parallel = QSpinBox()
        parallel.setObjectName('clusterParallelism')
        parallel.setRange(1,50)
        parallel.setValue(_ui_view.preferences.get('cluster_parallelism',2))
        parallel.setFixedWidth(90)
        parallel.setToolTip('На каждый кластер: столько же сетевых исполнителей и запросов в секунду. Стартовый запас — 2 запроса.')
        def set_parallel(value):
            configure_cluster_threads(_ui_view.api,value)
            _ui_view.api.request_policy.set_cluster_rate(value)
            _ui_view.preferences.update(cluster_parallelism=value,cluster_io_threads=value,cluster_request_rate=value)
            _ui_view._save_preferences()
        parallel.valueChanged.connect(set_parallel)
        general_form.addRow('Потоков и запросов/с на кластер',parallel)
        response_timeout = QSpinBox()
        response_timeout.setObjectName('clusterResponseTimeout')
        response_timeout.setRange(1, 120)
        response_timeout.setValue(_ui_view.preferences.get('cluster_response_timeout', 10))
        response_timeout.setFixedWidth(75)
        response_timeout.setToolTip('Ожидание соединения и ответа кластера. Не включает очередь запросов.')
        def set_response_timeout(value):
            _ui_view.api.response_timeout = value
            _ui_view.preferences['cluster_response_timeout'] = value
            _ui_view._save_preferences()
        response_timeout.valueChanged.connect(set_response_timeout)
        timeout_row = QHBoxLayout()
        timeout_row.setContentsMargins(0, 0, 0, 0)
        timeout_row.setSpacing(8)
        timeout_row.addWidget(response_timeout)
        timeout_row.addWidget(QLabel('с'))
        timeout_row.addStretch()
        general_form.addRow('Таймаут ответа кластера', timeout_row)
        from .fetch_plan import COLLECTIONS, required_collections
        from .widgets import MultiSelectMenu
        type_names = {'deployment': 'Deployment', 'pod': 'Pod', 'replicaset': 'ReplicaSet',
                      'statefulset': 'StatefulSet', 'daemonset': 'DaemonSet',
                      'replicationcontroller': 'ReplicationController', 'job': 'Job', 'cronjob': 'CronJob'}
        resource_types = QPushButton()
        resource_types.setObjectName('matrixResourceTypes')
        resource_types.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        menu = MultiSelectMenu(resource_types)
        menu.setToolTipsVisible(True)
        selected_types = _ui_view.preferences.get('matrix_resource_types')
        selected_types = required_collections(selected_types) if isinstance(selected_types, list) else {kind for _, kind in COLLECTIONS}
        def sync_type_dependencies():
            actions = {action.data(): action for action in menu.actions()}
            required = actions['deployment'].isChecked() and actions['pod'].isChecked()
            actions['replicaset'].setEnabled(not required)
            if required:
                actions['replicaset'].setChecked(True)
        def update_type_label():
            count = sum(action.isChecked() for action in menu.actions())
            resource_types.setText(f'Все ({count})' if count == len(COLLECTIONS) else f'Выбрано: {count}')
        def save_types():
            sync_type_dependencies()
            chosen = [action.data() for action in menu.actions() if action.isChecked()]
            _ui_view.preferences['matrix_resource_types'] = chosen
            _ui_view._save_preferences()
            _ui_view.api.cache.invalidate()
            if getattr(_ui_view, 'loading_matrix', False):
                _ui_view._matrix_manual_pending = True
            _ui_view.refresh()
            update_type_label()
        for _, kind in COLLECTIONS:
            action = menu.addAction(type_names[kind])
            action.setData(kind)
            action.setCheckable(True)
            action.setChecked(kind in selected_types)
            if kind == 'replicaset':
                action.setToolTip('Нужен для связи Pod с Deployment по UID владельца.')
            action.triggered.connect(save_types)
        sync_type_dependencies()
        update_type_label()
        resource_types.setMenu(menu)
        resource_types.setMinimumWidth(150)
        resource_types.setMinimumHeight(idle.sizeHint().height())
        general_form.addRow('Объекты Kubernetes', resource_types)
        client_row = QHBoxLayout()
        client = QLineEdit(_ui_view.store.preferences().get('kubectl_path', ''))
        client.setPlaceholderText('Автоматически из PATH')
        client_row.addWidget(client, 1)

        def set_client():
            try:
                if client.text().strip():
                    locate_kubectl(_ui_view.app_dir, client.text())
                _ui_view.preferences['kubectl_path'] = client.text().strip()
                _ui_view._save_preferences()
            except (OSError, ValueError) as exc:
                error(dialog, str(exc))

        def browse_client():
            path, _ = QFileDialog.getOpenFileName(dialog, 'Общий kubectl', str(_ui_view.app_dir), 'Все файлы (*)')
            if path:
                client.setText(path)
                set_client()
        choose = QPushButton('Обзор…')
        choose.clicked.connect(browse_client)
        client.editingFinished.connect(set_client)
        client_row.addWidget(choose)
        general_form.addRow('kubectl path', client_row)
        table = ConnectionList()
        table.setColumnCount(7)
        table.setProperty('clusterSettings', True)
        table.setRootIsDecorated(True)
        table.setItemsExpandable(True)
        table.setExpandsOnDoubleClick(False)
        table.setIndentation(18)
        table.setHorizontalHeaderLabels(['Имя', 'API server', 'Учётная запись', 'Мониторинг', 'Пароль сохранён', 'Доступ', ''])
        table.headerItem().setToolTip(3, 'Управляет опросом и отображением подключения в Quaber.')
        table.enable_text_copy({1: 'хост', 2: 'логин'})
        table.setEditTriggers(table.EditTrigger.NoEditTriggers)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        table.header().setStretchLastSection(False)
        table.header().setMinimumSectionSize(24)
        table.setMinimumHeight(160)
        table.headerItem().setToolTip(0, 'Нажмите строку или стрелку, чтобы раскрыть подключение. Ctrl+C / ПКМ — копировать хост или логин.')
        cluster_layout.addWidget(table, 1)
        from PyQt5.QtCore import QTimer
        access_background = PanelBackground(_ui_view.background, dialog)

        def row_menu(cluster, draft):
            holder = RowMenuHost(table)
            button = QToolButton(holder)
            button.setObjectName('clusterRowMenu')
            button.setText('⋮')
            button.setToolTip(f"Действия с подключением {cluster['name']}")
            button.setPopupMode(QToolButton.InstantPopup)
            button.setFixedSize(24, 32)
            actions = QMenu(button)
            configure = actions.addAction('Настроить' if draft else 'Настроить / войти')
            configure.triggered.connect(lambda _=False, c=cluster: edit(c))
            if not draft:
                check = actions.addAction('Проверить связь')
                check.triggered.connect(lambda _=False, c=cluster: check_cluster(c))
                toggle = actions.addAction('Отключить' if cluster.get('enabled') else 'Включить')
                toggle.triggered.connect(lambda _=False, c=cluster: toggle_connection(c['id'], not c['enabled']))
            actions.addSeparator()
            remove = actions.addAction('Удалить черновик' if draft else 'Удалить подключение…')
            remove.triggered.connect(lambda _=False, c=cluster: remove_cluster(c))
            button.setMenu(actions)
            button.move((holder.width() - button.width()) // 2,
                        (holder.height() - button.height()) // 2)
            return holder

        def display_rights(cid, profile):
            if sip.isdeleted(dialog):
                return
            for row in range(table.rowCount()):
                if table.item(row, 0).data(Qt.ItemDataRole.UserRole) == cid:
                    table.item(row, 5).setText(profile.get('level', 'Не определён'))
                    table.item(row, 5).setToolTip(profile.get('detail', ''))
                    break
        _ui_view.access_profile_updated.connect(display_rights)
        dialog.finished.connect(lambda _: _ui_view.access_profile_updated.disconnect(display_rights))

        def request_access(cluster, *, force=False):
            cid, login_signature = (cluster['id'], cluster.get('encryptedKubeconfig'))
            namespaces = list(getattr(_ui_view, 'snapshot', {}).get(cid, {}).get('namespaces', {}))

            def display(profile):
                current = next((c for c in _ui_view.store.clusters() if c['id'] == cid), None)
                if current is None or not current.get('enabled') or current.get('encryptedKubeconfig') != login_signature:
                    return
                profile = profile if isinstance(profile, dict) else {'level': 'Не определён', 'detail': 'Не получен ответ проверки прав.'}
                if _ui_view.store.update_access_profile(cid, login_signature, profile):
                    display_rights(cid, profile)
            access_background.submit(lambda: _ui_view.api.access_summary(cid, namespaces, force=force),
                                     display, lambda message: display({'level': 'Не определён', 'detail': message}))

        def populate():
            highlight_animation = getattr(dialog, '_highlight_animation', None)
            if highlight_animation is not None:
                highlight_animation.stop()
                dialog._highlight_animation = None
            table._highlight_ids.clear()
            table._highlight_level = 0.0
            pending_open[0] = None
            for animation in animations.values():
                animation.stop()
                animation.deleteLater()
            animations.clear()
            for editor in editors.values():
                editor.deleteLater()
            editors.clear()
            blocked = table.blockSignals(True)
            clusters = sorted(_ui_view.store.clusters(), key=lambda c: (c['username'].casefold(), c['name'].casefold()))
            table.clear()
            table.setRowCount(len(clusters) + len(drafts))
            account_names = {account['id']: account['name'] for account in _ui_view.store.accounts()}
            for row, cluster in enumerate([*clusters, *drafts]):
                draft = row >= len(clusters)
                for col, value in enumerate(((cluster.get('entered_name') or cluster['name']) if draft else cluster['name'],
                                              cluster.get('server', ''), account_names.get(cluster.get('accountId'), '—') if draft else cluster.get('accountName') or cluster.get('username', '—'),
                                              'Черновик' if draft else 'Включён' if cluster['enabled'] else 'Отключён',
                                              'Нет' if draft else 'Да' if cluster.get('encryptedPassword') else 'Нет')):
                    table.setItem(row, col, item(value))
                table.item(row, 0).setData(Qt.ItemDataRole.UserRole, cluster['id'])
                entry = table.topLevelItem(row)
                child = QTreeWidgetItem(entry)
                child.setFirstColumnSpanned(True)
                child.setFlags(Qt.ItemFlag.ItemIsEnabled)
                table.setItemWidget(entry, 6, row_menu(cluster, draft))
                if draft:
                    table.setItem(row, 5, item('Заполните поля'))
                    continue
                entry.setToolTip(2, 'Логин: ' + cluster['username'])
                entry.setToolTip(3, 'Отключённое подключение не опрашивается. Ресурсы кластера продолжат работать.')
                profile = cluster.get('accessProfile', {})
                table.setItem(row, 5, item(profile.get('level', 'Не проверен') if cluster.get('enabled') else 'Отключён'))
                table.item(row, 5).setToolTip(profile.get('detail', ''))
            table._fitted_schema = None
            table.resizeColumnsToContents()
            table.setColumnWidth(6, 38)
            table.header().setSectionResizeMode(5, table.header().Stretch)
            table.clearSelection()
            table.setCurrentItem(None)
            table.blockSignals(blocked)
            _ui_view._sync_cluster_alerts()
            return clusters
        def toggle_connection(cid, enabled):
            try:
                _ui_view.store.set_cluster_enabled(cid, enabled)
                if not enabled:
                    _ui_view.background.submit(lambda: _ui_view.proxy.close_disabled(cid), monitor=False)
                _ui_view.refresh()
            except (ValueError, OSError) as exc:
                error(dialog, str(exc))
            finally:
                def refresh_open_dialog():
                    from PyQt5 import sip
                    if not _ui_view._closing and not sip.isdeleted(dialog) and dialog.isVisible():
                        populate()
                QTimer.singleShot(0, refresh_open_dialog)

        clusters = populate()

        def edit(cluster=None):
            nonlocal clusters
            if cluster is None:
                used = {name.casefold() for c in [*clusters, *drafts]
                        for name in (c['name'], c.get('entered_name') or c['name'])}
                number = 1
                while f'cluster_{number}' in used: number += 1
                cluster = {'id': f'draft-{number}', 'name': f'cluster_{number}', 'server': ''}
                drafts.append(cluster)
                save_drafts()
                clusters = populate()
            for row in range(table.rowCount()):
                if table.item(row, 0).data(Qt.ItemDataRole.UserRole) == cluster['id']:
                    open_editor(table.topLevelItem(row))
                    table.scrollToItem(table.topLevelItem(row))
                    break

        def expand_editor(entry):
            cid = entry.data(0, Qt.ItemDataRole.UserRole)
            if cid in editors:
                host = table.itemWidget(entry.child(0), 0)
                if host is not None:
                    animate_editor(entry, 0, host.natural_height)
                return
            cluster = next((c for c in _ui_view.store.clusters() if c['id'] == cid), None)
            draft = next((d for d in drafts if d['id'] == cid), None)
            if cluster is None and draft is None: return
            def open_accounts():
                dialog.sections.setCurrentRow(1)
            editor = ClusterDialog(_ui_view, _ui_view.store, _ui_view.app_dir, cluster, open_accounts=open_accounts)
            if cluster is not None:
                editor.connection_checked.connect(lambda cid: request_access(
                    next(c for c in _ui_view.store.clusters() if c['id'] == cid), force=True))
            if draft:
                editor.name.setPlaceholderText(draft['name'])
                editor.name.setText(draft.get('entered_name', ''))
                editor.server.setText(draft.get('server', ''))
                editor.account.setCurrentIndex(max(0, editor.account.findData(draft.get('accountId'))))
                if draft.get('controllerTimeZone'):
                    editor.controller_timezone.setCurrentIndex(max(0, editor.controller_timezone.findData(draft['controllerTimeZone'])))
                editor.communal_cluster.setChecked(bool(draft.get('communalCluster')))
                def remember_draft(*_):
                    draft.update(entered_name=editor.name.text(), server=editor.server.text(),
                                 accountId=editor.account.currentData(), controllerTimeZone=editor.controller_timezone.text(),
                                 communalCluster=editor.communal_cluster.isChecked())
                    entry.setText(0, editor.name.text().strip() or draft['name'])
                    entry.setText(1, editor.server.text())
                    entry.setText(2, next((a['name'] for a in _ui_view.store.accounts() if a['id'] == editor.account.currentData()), '—'))
                    save_drafts()
                editor.name.textChanged.connect(remember_draft)
                editor.server.textChanged.connect(remember_draft)
                editor.account.currentIndexChanged.connect(remember_draft)
                editor.controller_timezone.currentIndexChanged.connect(remember_draft)
                editor.communal_cluster.toggled.connect(remember_draft)
            host = ConnectionEditorHost(table)
            layout = QVBoxLayout(host.content)
            layout.setContentsMargins(24, 8, 16, 8)
            layout.setSpacing(6)
            layout.addWidget(editor.form_widget)
            layout.addWidget(editor.status)
            layout.addWidget(editor.buttons)
            for widget in (editor.form_widget, editor.status, editor.buttons):
                widget.setVisible(widget is not editor.status or bool(editor.status.text()))
            layout.activate()
            child = entry.child(0)
            host.setMaximumHeight(0)
            table.setItemWidget(child, 0, host)
            target_height = host.measured_height()
            host.natural_height = target_height
            host.content.setFixedHeight(target_height)
            host.content.show()
            child.setSizeHint(0, QSize(0, 0))
            editors[cid] = editor
            animate_editor(entry, 0, target_height)
            def resize_for_status():
                if editors.get(cid) is not editor or sip.isdeleted(host) or sip.isdeleted(table):
                    return
                target = host.measured_height()
                if target == host.natural_height:
                    return
                host.natural_height = target
                host.content.setFixedHeight(target)
                if entry.isExpanded():
                    animate_editor(entry, host.height(), target)
            editor.status.contentChanged.connect(lambda: QTimer.singleShot(0, resize_for_status))
            host.widthChanged.connect(lambda: QTimer.singleShot(0, resize_for_status))
            QTimer.singleShot(0, resize_for_status)
            def saved():
                nonlocal clusters
                if draft:
                    drafts.remove(draft)
                    save_drafts()
                clusters = populate()
                _ui_view.refresh()
                refreshed = next((c for c in clusters if c['id'] == (cluster or {}).get('id')),
                                 None) if cluster else next((c for c in clusters if c['name'] == (editor.name.text().strip() or editor.name.placeholderText())), None)
                if refreshed and refreshed.get('enabled') and not refreshed.get('accessProfile'):
                    request_access(refreshed, force=True)
            editor.accepted.connect(saved)
            def canceled():
                animation = animations.pop(cid, None)
                if animation is not None:
                    animation.stop()
                    animation.deleteLater()
                table.collapseItem(entry)
                table.removeItemWidget(child, 0)
                editors.pop(cid, None)
                editor.deleteLater()
            editor.rejected.connect(canceled)

        def animate_editor(entry, start, end, collapse=False, after=None):
            cid = entry.data(0, Qt.ItemDataRole.UserRole)
            old = animations.pop(cid, None)
            if old is not None:
                old.stop()
                old.deleteLater()
            child = entry.child(0)
            host = table.itemWidget(child, 0) if child is not None else None
            if host is None:
                if collapse:
                    table.collapseItem(entry)
                return
            animation = QVariantAnimation(dialog)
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
                if animations.get(cid) is animation:
                    animations.pop(cid, None)
                    if collapse:
                        table.collapseItem(entry)
                        if after is not None:
                            after()
                    else:
                        host.setMaximumHeight(end)
                animation.deleteLater()
            animation.finished.connect(finished)
            animations[cid] = animation
            animation.start()

        def close_editor(entry, after=None):
            child = entry.child(0)
            host = table.itemWidget(child, 0) if child is not None else None
            if host is None:
                table.collapseItem(entry)
                if after is not None:
                    after()
            else:
                animate_editor(entry, host.height(), 0, collapse=True, after=after)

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
        def choose_config():
            path, _ = QFileDialog.getOpenFileName(dialog, 'Импорт kubeconfig', '', 'Все файлы (*)')
            if not path:
                return
            from .kubeconfig_import import read_contexts

            def choose_contexts(entries):
                selection = QDialog(dialog)
                selection.setWindowTitle('Контексты kubeconfig')
                selection.resize(650, 360)
                box = QVBoxLayout(selection)
                listing = QListWidget()
                box.addWidget(listing)
                for entry in entries:
                    choice = QListWidgetItem(f"{entry['name']} · {entry['server']} · {entry['username']}")
                    choice.setCheckState(Qt.CheckState.Checked)
                    listing.addItem(choice)
                actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
                actions.button(QDialogButtonBox.StandardButton.Ok).setText('Добавить')
                actions.button(QDialogButtonBox.StandardButton.Cancel).setText('Отмена')
                actions.accepted.connect(selection.accept)
                actions.rejected.connect(selection.reject)
                box.addWidget(actions)
                if run_dialog(selection) != QDialog.DialogCode.Accepted:
                    return
                chosen = [entry for index, entry in enumerate(entries) if listing.item(index).checkState() == Qt.CheckState.Checked]

                def done(imported):
                    nonlocal clusters
                    clusters = populate()
                    _ui_view.refresh()
                    from .identity_gate import WHOAMI
                    for cluster in imported:
                        def verify(cid=cluster['id']):
                            review = _ui_view.api.request(cid, WHOAMI, 'POST',
                                {'apiVersion': 'authentication.k8s.io/v1', 'kind': 'SelfSubjectReview'})
                            username = review.get('status', {}).get('userInfo', {}).get('username')
                            if not username or username == 'system:anonymous':
                                raise ValueError('Проверка пользователя не подтвердила вход.')
                            return username
                        access_background.submit(verify, lambda _, c=cluster: request_access(c),
                            lambda message, c=cluster: error(dialog, f"{c['name']}: {message}"))
                access_background.submit(lambda: _ui_view.store.import_contexts(chosen), done, lambda message: error(dialog, message))
            access_background.submit(lambda: read_contexts(path), choose_contexts, lambda message: error(dialog, message))
        def check_cluster(cluster):
            def checked(count):
                request_access(cluster, force=True)
                QMessageBox.information(dialog, 'Quaber', f'Подключение работает. Namespaces: {count}')
            _ui_view.background.submit(lambda: len(_ui_view.api.namespaces(cluster['id'])),
                checked,
                lambda message: error(dialog, message))

        def remove_cluster(cluster):
            nonlocal clusters
            if cluster in drafts:
                drafts.remove(cluster)
                save_drafts()
                clusters = populate()
                return
            if cluster and confirm(dialog, 'Удаление подключения', f"Удалить подключение {cluster['name']} и данные входа? Кластер останется."):
                _ui_view.background.submit(lambda: _ui_view.proxy.close(cluster['id']))
                _ui_view.store.delete_cluster(cluster['id'])
                clusters = populate()
                _ui_view.refresh()

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 4, 0, 0)
        add = QToolButton()
        add.setObjectName('addCluster')
        add.setText('Добавить кластер')
        add.setToolTip('Добавить подключение. Новый кластер Kubernetes не создаётся.')
        add.setPopupMode(QToolButton.InstantPopup)
        add_menu = QMenu(add)
        add_menu.addAction('По API', lambda: edit())
        add_menu.addAction('Из kubeconfig', choose_config)
        add.setMenu(add_menu)
        footer.addWidget(add)
        footer.addStretch()
        journal = QPushButton('Журнал действий')
        journal.setToolTip('История операций изменения: начало, результат и выбранная цель.')

        def show_journal():

            def display(records):
                content = '\n'.join((f"{record.get('time', '')} · {record.get('phase', '')} · {record.get('action', '')} · {record.get('clusterId', '')} · {record.get('namespace', '')}/{record.get('name', '')} · {record.get('operationId', '')}" for record in reversed(records))) or 'Действий пока нет.'
                run_dialog(TextDialog(_ui_view, 'Журнал действий', content))
            _ui_view.background.submit(_ui_view.store.recent_audit, display, lambda message: error(_ui_view, message))
        journal.clicked.connect(show_journal)
        footer.addWidget(journal)
        cluster_layout.addLayout(footer)
        show_clusters = QCheckBox('Названия кластеров рядом с namespace')
        show_clusters.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        show_clusters.setChecked(_ui_view.preferences.get('show_cluster_names', True))

        def set_cluster_names(checked):
            _ui_view.preferences['show_cluster_names'] = checked
            _ui_view._save_preferences()
            _ui_view.render_matrix()
        show_clusters.toggled.connect(set_cluster_names)
        general_form.addRow('', show_clusters)
        theme = QComboBox()
        theme.setObjectName('settingsTheme')
        theme.addItem('Dark Modern', 'dark')
        theme.addItem('Light Modern', 'light')
        theme.setCurrentIndex(1 if _ui_view.preferences.get('theme') == 'light' else 0)
        theme.currentIndexChanged.connect(lambda index: _ui_view._select_theme(theme.itemData(index)))
        theme.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        general_form.addRow('Цветовая тема', theme)
        dialog.add_section('Общее', general)
        accounts = accounts_page(dialog, _ui_view.store, accounts_changed)
        dialog.add_section('Учётные записи', accounts)
        dialog.add_section('Кластеры', cluster_area)
        def section_changed(row):
            if row != 2: access_background.cancel_reads()
            if row == 1: accounts.reload()
            elif row == 2:
                if editors:
                    for editor in editors.values():
                        editor.reload_accounts(editor.account.currentData())
                else: populate()
        dialog.sections.currentRowChanged.connect(section_changed)
        def reveal_debug():
            if dialog.sections.count() == 4: return
            debug = QWidget()
            form = QFormLayout(debug)
            form.setContentsMargins(0, 0, 0, 0)
            form.setFormAlignment(Qt.AlignTop)
            transport = QComboBox()
            transport.setObjectName('apiTransport')
            transport.addItem('kubectl proxy', 'proxy')
            transport.addItem('HTTPS', 'https')
            transport.setCurrentIndex(transport.findData(_ui_view.preferences.get('api_transport', 'proxy')))
            transport.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            def set_transport():
                mode = transport.currentData()
                _ui_view.api.set_transport_mode(mode)
                _ui_view.preferences['api_transport'] = mode
                _ui_view._save_preferences()
            transport.currentIndexChanged.connect(set_transport)
            form.addRow('Подключение к API', transport)
            speed = QCheckBox('Замер скорости')
            speed.setObjectName('speedMeasurement')
            speed.setChecked(_ui_view.speed_trace.enabled)
            speed.setToolTip('Записывать длительность запросов и этапов загрузки по каждому кластеру в журнал. Настройка сохраняется, чтобы следующий запуск измерялся с самого начала.')
            def set_speed(enabled):
                _ui_view.speed_trace.set_enabled(enabled)
                _ui_view.preferences['speed_measurement'] = enabled
                _ui_view._save_preferences()
            speed.toggled.connect(set_speed)
            form.addRow('', speed)
            minimum = QSpinBox()
            minimum.setObjectName('speedMinimumMs')
            minimum.setRange(0, 600_000)
            minimum.setValue(_ui_view.speed_trace.min_duration_ms)
            minimum.setFixedWidth(110)
            minimum.setEnabled(speed.isChecked())
            minimum.setToolTip('0 — записывать все этапы. При большем значении записываются только операции не короче указанного времени; отметки без длительности скрываются.')
            def set_minimum(value):
                _ui_view.speed_trace.set_min_duration(value)
                _ui_view.preferences['speed_min_ms'] = value
                _ui_view._save_preferences()
            minimum.valueChanged.connect(set_minimum)
            speed.toggled.connect(minimum.setEnabled)
            minimum_row = QHBoxLayout()
            minimum_row.setContentsMargins(0, 0, 0, 0)
            minimum_row.setSpacing(8)
            minimum_row.addWidget(minimum)
            minimum_row.addWidget(QLabel('мс'))
            minimum_row.addStretch()
            form.addRow('Показывать операции от', minimum_row)
            skip_arithmetic = QCheckBox('Без примера для режима администратора')
            skip_arithmetic.setObjectName('disableAdminArithmetic')
            skip_arithmetic.setChecked(_ui_view.preferences.get('disable_admin_arithmetic', False))
            def set_skip_arithmetic(enabled):
                _ui_view.preferences['disable_admin_arithmetic'] = enabled
                _ui_view._save_preferences()
                _ui_view.shell_actions.update_mode()
            skip_arithmetic.toggled.connect(set_skip_arithmetic)
            form.addRow('', skip_arithmetic)
            dialog.add_section('Инструменты отладки', debug)
        dialog.reveal_debug = reveal_debug
        if getattr(_ui_view, '_debug_tools_unlocked', False): reveal_debug()
        if self.highlight_cluster_ids:
            dialog.sections.setCurrentRow(2)
            def highlight_unresponsive():
                if sip.isdeleted(dialog) or not dialog.isVisible():
                    return
                target_ids = set(self.highlight_cluster_ids)
                entries = [table.topLevelItem(row) for row in range(table.rowCount())
                           if table.topLevelItem(row).data(0, Qt.ItemDataRole.UserRole) in target_ids]
                if not entries:
                    return
                table.scrollToItem(entries[0])
                table._highlight_ids = {entry.data(0, Qt.ItemDataRole.UserRole) for entry in entries}
                animation = QVariantAnimation(dialog)
                animation.setDuration(1400)
                animation.setLoopCount(1)
                animation.setStartValue(0.0)
                animation.setKeyValueAt(0.5, 1.0)
                animation.setEndValue(0.0)
                animation.setEasingCurve(QEasingCurve.InOutSine)
                def frame(level):
                    table._highlight_level = float(level)
                    table.viewport().update()
                def finished():
                    table._highlight_ids.clear()
                    table.viewport().update()
                    dialog._highlight_animation = None
                animation.valueChanged.connect(frame)
                animation.finished.connect(finished)
                dialog.finished.connect(lambda _: animation.stop())
                dialog._highlight_animation = animation
                animation.start()
            QTimer.singleShot(0, highlight_unresponsive)
        run_dialog(dialog)
