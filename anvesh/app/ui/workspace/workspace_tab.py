from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Signal

class WorkspaceTab(QWidget):
    """
    Base class for any persistent workspace tab.
    Each tab isolates its own state (e.g., search queries, reader scroll, RAG context).
    """
    
    # Emitted when the tab's title or icon changes
    tab_info_changed = Signal(str, str)  # (tab_id, new_title)
    
    # Emitted when the tab wants to close itself
    close_requested = Signal(str)  # (tab_id)
    
    def __init__(self, tab_id: str, title: str, icon_name: str = ""):
        super().__init__()
        self.tab_id = tab_id
        self._title = title
        self._icon_name = icon_name
        self._is_processing = False
        
    @property
    def title(self) -> str:
        return self._title
        
    @title.setter
    def title(self, value: str):
        if self._title != value:
            self._title = value
            self.tab_info_changed.emit(self.tab_id, value)
            
    @property
    def icon_name(self) -> str:
        return self._icon_name
        
    def activate(self):
        """Called when the tab is brought to the front."""
        pass
        
    def deactivate(self):
        """Called when the tab is no longer the active foreground tab."""
        pass
        
    def dispose(self):
        """Cleanly tear down any isolated background workers, threads, or heavy resources."""
        pass
