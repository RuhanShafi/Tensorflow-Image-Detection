import sys
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox

from ui.main_window import MainWindow
from ui.theme import FONT_FAMILIES, STYLESHEET
from model.loader import Predictor


MODEL_PATH = "model/model.tflite"
PDF_PATH = "docs/model_explainer.pdf"

def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Face Classifier")
    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPointSize(11)
    app.setFont(font)
    app.setStyleSheet(STYLESHEET)

    try:
        predictor = Predictor(MODEL_PATH)
    except Exception as e:
        QMessageBox.critical(None, "Model Load Error", f"Could not load model:\n{e}")
        sys.exit(1)

    window = MainWindow(predictor=predictor, pdf_path=PDF_PATH)
    window.show()

    sys.exit(app.exec())

if __name__ == "__main__":
    main()