# CAPTCHA Solver Research Project

## Описание
Исследовательский проект по анализу эффективности CAPTCHA-систем против современной автоматизации.

## Цель исследования
Проверить, насколько эффективна CAPTCHA в защите от автоматизированных систем, используя только классические методы Computer Vision (без нейросетей).

## Результаты
- **Three-Part CAPTCHA**: 70% успешных решений (7/10 тестов)
- **Puzzle Slider CAPTCHA**: 80% успешных решений (4/5 тестов)
- **Среднее время решения**: 1-2 секунды

## Технологии
- Python 3.8+
- OpenCV 4.8+ (компьютерное зрение)
- NumPy (численные операции)
- Selenium (автоматизация браузера)

## Основные файлы
- `captcha_solver_simple.py` - основной алгоритм решения CAPTCHA
- `RESEARCH_REPORT.md` - полный технический отчет
- `PRESENTATION_SLIDES.md` - слайды презентации
- `SPEAKING_NOTES.md` - заметки для выступления
- `CAPTCHA_Research_Report_v2.docx` - финальный отчет (Word)
- `CAPTCHA_Research_Presentation_v2.pptx` - финальная презентация (PowerPoint)

## Установка
```bash
pip install opencv-python==4.8.1.78
pip install numpy==1.24.3
pip install selenium==4.15.2
```

## Использование
```python
from captcha_solver_simple import CaptchaSolver

solver = CaptchaSolver()
result = solver.solve("background.jpg", ["image1.png", "image2.png", "image3.png"])
```

## Выводы
Исследование показало, что современные CAPTCHA-системы обходятся классическими методами Computer Vision без использования машинного обучения. Рекомендуется использовать многоуровневую защиту:
- Browser fingerprinting
- Behavioral analysis (ML)
- Risk scoring (0-100)
- CAPTCHA как последний рубеж (только для высокого риска)

## Автор
Исследовательский проект, январь 2026
