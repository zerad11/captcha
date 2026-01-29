import cv2
import numpy as np
from pathlib import Path


class CaptchaSolverSimple:
    """Простой решатель 3-part капчи: цветовая фильтрация + сопоставление по форме"""

    def __init__(self, debug_folder="debug_output"):
        self.debug_folder = Path(debug_folder)
        self.debug_folder.mkdir(exist_ok=True)

    def extract_template_contour(self, image):
        """Извлекает контур из шаблона (с альфа-каналом или без)"""
        if image is None:
            return None

        # Если есть альфа-канал, используем его как маску
        if len(image.shape) == 3 and image.shape[2] == 4:
            alpha = image[:, :, 3]
            _, binary = cv2.threshold(alpha, 127, 255, cv2.THRESH_BINARY)
        else:
            # Конвертируем в grayscale и бинаризуем
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
            _, binary = cv2.threshold(gray, 127, 255, cv2.THRESH_BINARY)

        # Находим контуры
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return None

        # Возвращаем самый большой контур
        return max(contours, key=cv2.contourArea)

    def compute_shape_features(self, contour):
        """Вычисляет геометрические признаки контура"""
        area = cv2.contourArea(contour)
        if area < 10:
            return None

        perimeter = cv2.arcLength(contour, True)
        x, y, w, h = cv2.boundingRect(contour)

        # Аспект (соотношение сторон)
        aspect_ratio = float(w) / h if h > 0 else 1.0

        # Компактность (4π·area / perimeter²) - для круга = 1
        circularity = (4 * np.pi * area) / (perimeter ** 2) if perimeter > 0 else 0

        # Extent - отношение area к bounding box
        bbox_area = w * h
        extent = float(area) / bbox_area if bbox_area > 0 else 0

        # Solidity - отношение area к convex hull area
        hull = cv2.convexHull(contour)
        hull_area = cv2.contourArea(hull)
        solidity = float(area) / hull_area if hull_area > 0 else 0

        return {
            'area': area,
            'aspect_ratio': aspect_ratio,
            'circularity': circularity,
            'extent': extent,
            'solidity': solidity
        }

    def extract_template_color(self, template_image):
        """
        Извлекает доминирующий цвет из шаблона.
        Возвращает название цвета из нашего набора (red1, green, pink и т.д.)
        """
        if template_image is None:
            return None

        # Получаем маску (альфа-канал или по яркости)
        if len(template_image.shape) == 3 and template_image.shape[2] == 4:
            # Есть альфа-канал
            bgr = template_image[:, :, :3]
            alpha = template_image[:, :, 3]
            mask = alpha > 127
        else:
            # Нет альфа - используем всё изображение
            bgr = template_image
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            mask = gray < 250  # Исключаем почти белые пиксели

        # Конвертируем в HSV
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)

        # Извлекаем HSV значения только для видимых пикселей
        h_values = hsv[:, :, 0][mask]
        s_values = hsv[:, :, 1][mask]
        v_values = hsv[:, :, 2][mask]

        if len(h_values) == 0:
            return None

        # Медианные значения HSV
        h_median = np.median(h_values)
        s_median = np.median(s_values)
        v_median = np.median(v_values)

        # Классифицируем цвет по HSV диапазонам
        # (те же диапазоны что используем для регионов)
        color_ranges = [
            ("red1", 0, 10, 100, 255, 100, 255),
            ("red2", 170, 180, 100, 255, 100, 255),
            ("orange", 10, 20, 150, 255, 150, 255),
            ("cyan", 80, 100, 50, 255, 50, 255),
            ("blue", 100, 130, 50, 255, 50, 255),
            ("blue_pale", 100, 130, 30, 80, 100, 255),
            ("purple", 130, 150, 100, 255, 100, 255),
            ("pink", 150, 170, 100, 255, 100, 255),
            ("green", 35, 80, 100, 255, 100, 255),
            ("white", 0, 180, 0, 50, 200, 255),
        ]

        for color_name, h_min, h_max, s_min, s_max, v_min, v_max in color_ranges:
            if h_min <= h_median <= h_max and s_min <= s_median <= s_max and v_min <= v_median <= v_max:
                return color_name

        # Fallback - определяем по H каналу (основной цветовой тон)
        if h_median < 10 or h_median > 170:
            return "red1"
        elif 10 <= h_median < 20:
            return "orange"
        elif 20 <= h_median < 35:
            return "yellow"
        elif 35 <= h_median < 80:
            return "green"
        elif 80 <= h_median < 100:
            return "cyan"
        elif 100 <= h_median < 130:
            return "blue"
        elif 130 <= h_median < 150:
            return "purple"
        elif 150 <= h_median < 170:
            return "pink"

        return "unknown"

    def color_distance(self, color1, color2):
        """
        Возвращает 'расстояние' между двумя цветами.
        0 = точное совпадение, 1 = близкие цвета, 2+ = далёкие
        """
        if color1 == color2:
            return 0

        # Группы близких цветов
        similar_groups = [
            {'red1', 'red2', 'orange'},
            {'pink', 'purple'},
            {'blue', 'cyan', 'blue_pale'},
            {'green'},
            {'white'},
        ]

        for group in similar_groups:
            if color1 in group and color2 in group:
                return 1

        return 2

    def match_template_to_region(self, template_img, region, background):
        """
        Сопоставляет шаблон с регионом используя нормализованное сравнение масок.
        Возвращает score (выше = лучше совпадение).
        """
        # 1. Извлекаем маску шаблона
        if len(template_img.shape) == 3 and template_img.shape[2] == 4:
            tmpl_alpha = template_img[:, :, 3]
            _, tmpl_mask = cv2.threshold(tmpl_alpha, 127, 255, cv2.THRESH_BINARY)
        else:
            tmpl_gray = cv2.cvtColor(template_img, cv2.COLOR_BGR2GRAY) if len(template_img.shape) == 3 else template_img
            _, tmpl_mask = cv2.threshold(tmpl_gray, 200, 255, cv2.THRESH_BINARY_INV)

        tmpl_contours, _ = cv2.findContours(tmpl_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not tmpl_contours:
            return 0.0

        tmpl_contour = max(tmpl_contours, key=cv2.contourArea)

        # 2. Создаём маску региона из его контура
        x, y, w, h = region['bbox']
        region_mask = np.zeros((h, w), dtype=np.uint8)
        # Смещаем контур к началу координат
        shifted_contour = region['contour'] - np.array([x, y])
        cv2.drawContours(region_mask, [shifted_contour], -1, 255, -1)

        # 3. Нормализуем размеры - приводим обе маски к одинаковому размеру (64x64)
        norm_size = 64

        # Resize template mask
        tx, ty, tw, th = cv2.boundingRect(tmpl_contour)
        tmpl_cropped = tmpl_mask[ty:ty+th, tx:tx+tw]
        if tmpl_cropped.size == 0:
            return 0.0
        tmpl_resized = cv2.resize(tmpl_cropped, (norm_size, norm_size), interpolation=cv2.INTER_NEAREST)

        # Resize region mask
        if region_mask.size == 0:
            return 0.0
        region_resized = cv2.resize(region_mask, (norm_size, norm_size), interpolation=cv2.INTER_NEAREST)

        # 4. Сравниваем маски
        scores = []

        # 4.1 IoU (Intersection over Union)
        intersection = np.logical_and(tmpl_resized > 0, region_resized > 0).sum()
        union = np.logical_or(tmpl_resized > 0, region_resized > 0).sum()
        iou_score = intersection / union if union > 0 else 0
        scores.append(iou_score)

        # 4.2 XOR difference (меньше = лучше совпадение)
        xor_diff = np.logical_xor(tmpl_resized > 0, region_resized > 0).sum()
        total_pixels = norm_size * norm_size
        xor_score = 1.0 - (xor_diff / total_pixels)
        scores.append(xor_score)

        # 4.3 matchShapes на контурах
        shape_dist = cv2.matchShapes(tmpl_contour, region['contour'], cv2.CONTOURS_MATCH_I1, 0)
        shape_score = max(0.0, 1.0 - shape_dist * 2)  # Усиливаем штраф за различия
        scores.append(shape_score)

        # 4.4 Геометрические признаки
        tmpl_features = self.compute_shape_features(tmpl_contour)
        region_features = self.compute_shape_features(region['contour'])

        if tmpl_features and region_features:
            # Aspect ratio
            aspect_diff = abs(tmpl_features['aspect_ratio'] - region_features['aspect_ratio'])
            aspect_score = max(0.0, 1.0 - aspect_diff)
            scores.append(aspect_score)

            # Solidity (форма с дырками vs сплошная)
            solid_diff = abs(tmpl_features['solidity'] - region_features['solidity'])
            solid_score = max(0.0, 1.0 - solid_diff * 2)
            scores.append(solid_score)

            # Extent
            extent_diff = abs(tmpl_features['extent'] - region_features['extent'])
            extent_score = max(0.0, 1.0 - extent_diff * 2)
            scores.append(extent_score)
        else:
            scores.extend([0.5, 0.5, 0.5])

        # 4.5 Template matching на масках (дополнительная проверка)
        try:
            result = cv2.matchTemplate(region_resized, tmpl_resized, cv2.TM_CCOEFF_NORMED)
            tm_score = (result[0, 0] + 1) / 2  # Нормализуем от [-1,1] к [0,1]
            scores.append(tm_score)
        except:
            scores.append(0.5)

        # Взвешенная комбинация всех scores
        weights = [0.25, 0.20, 0.20, 0.10, 0.10, 0.05, 0.10]  # IoU, XOR, shape, aspect, solidity, extent, TM
        combined = sum(w * s for w, s in zip(weights, scores))

        return combined

    def match_template_multiscale(self, template_img, background, scales=None):
        """
        Multi-scale template matching - ищет шаблон на фоне с разными масштабами.
        Возвращает (best_loc, best_score, best_scale).
        """
        if scales is None:
            scales = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0]

        # Извлекаем маску шаблона
        if len(template_img.shape) == 3 and template_img.shape[2] == 4:
            tmpl_alpha = template_img[:, :, 3]
            _, tmpl_mask = cv2.threshold(tmpl_alpha, 127, 255, cv2.THRESH_BINARY)
            tmpl_gray = cv2.cvtColor(template_img[:, :, :3], cv2.COLOR_BGR2GRAY)
        else:
            tmpl_gray = cv2.cvtColor(template_img, cv2.COLOR_BGR2GRAY) if len(template_img.shape) == 3 else template_img
            _, tmpl_mask = cv2.threshold(tmpl_gray, 200, 255, cv2.THRESH_BINARY_INV)

        bg_gray = cv2.cvtColor(background, cv2.COLOR_BGR2GRAY)

        best_score = -1
        best_loc = None
        best_scale = 1.0

        for scale in scales:
            # Масштабируем шаблон
            new_w = int(tmpl_gray.shape[1] * scale)
            new_h = int(tmpl_gray.shape[0] * scale)

            if new_w < 5 or new_h < 5:
                continue
            if new_w > bg_gray.shape[1] or new_h > bg_gray.shape[0]:
                continue

            scaled_tmpl = cv2.resize(tmpl_gray, (new_w, new_h))
            scaled_mask = cv2.resize(tmpl_mask, (new_w, new_h))

            # Template matching БЕЗ маски (маска может вызывать inf)
            try:
                result = cv2.matchTemplate(bg_gray, scaled_tmpl, cv2.TM_CCOEFF_NORMED)
                _, max_val, _, max_loc = cv2.minMaxLoc(result)

                # Проверяем на inf/nan
                if np.isfinite(max_val) and max_val > best_score:
                    best_score = max_val
                    best_loc = (max_loc[0] + new_w // 2, max_loc[1] + new_h // 2)  # Центр
                    best_scale = scale
            except Exception as e:
                pass

        # Проверяем результат
        if best_score < 0 or not np.isfinite(best_score):
            return None, 0.0, 1.0

        return best_loc, best_score, best_scale

    def match_templates_orb(self, templates, regions, background):
        """
        Сопоставляет шаблоны с регионами используя ORB feature matching.
        Возвращает список индексов регионов для каждого шаблона.
        """
        orb = cv2.ORB_create(nfeatures=100)
        bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)

        # Матрица scores
        n_templates = len(templates)
        n_regions = len(regions)
        scores = np.zeros((n_templates, n_regions))

        for i, tmpl in enumerate(templates):
            tmpl_img = tmpl['image']

            # Конвертируем шаблон в grayscale
            if len(tmpl_img.shape) == 3:
                if tmpl_img.shape[2] == 4:
                    tmpl_gray = cv2.cvtColor(tmpl_img[:, :, :3], cv2.COLOR_BGR2GRAY)
                else:
                    tmpl_gray = cv2.cvtColor(tmpl_img, cv2.COLOR_BGR2GRAY)
            else:
                tmpl_gray = tmpl_img

            # Находим keypoints шаблона
            kp1, des1 = orb.detectAndCompute(tmpl_gray, None)

            if des1 is None or len(kp1) < 3:
                continue

            for j, region in enumerate(regions):
                # Вырезаем регион с небольшим отступом
                x, y, w, h = region['bbox']
                pad = 10
                x1 = max(0, x - pad)
                y1 = max(0, y - pad)
                x2 = min(background.shape[1], x + w + pad)
                y2 = min(background.shape[0], y + h + pad)

                region_crop = background[y1:y2, x1:x2]
                if region_crop.size == 0:
                    continue

                region_gray = cv2.cvtColor(region_crop, cv2.COLOR_BGR2GRAY)

                # Находим keypoints региона
                kp2, des2 = orb.detectAndCompute(region_gray, None)

                if des2 is None or len(kp2) < 3:
                    continue

                # Сопоставляем
                try:
                    matches = bf.match(des1, des2)
                    if len(matches) > 0:
                        # Score = количество хороших совпадений / общее число keypoints
                        good_matches = [m for m in matches if m.distance < 50]
                        scores[i, j] = len(good_matches) / max(len(kp1), len(kp2))
                except:
                    pass

        return scores

    def extract_color_regions(self, image, min_area=200, max_area=15000):
        """Извлекает цветные регионы с фона"""
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)

        # Цветовые диапазоны - яркие цвета (исключая жёлтые/коричневые)
        color_ranges = [
            ("red1", (0, 100, 100), (10, 255, 255)),
            ("red2", (170, 100, 100), (180, 255, 255)),
            ("orange", (10, 150, 100), (25, 255, 255)),
            ("cyan", (80, 100, 100), (105, 255, 255)),  # Строже: S>=100, V>=100 для отделения от фона
            ("blue", (105, 100, 100), (130, 255, 255)),  # Строже: S>=100, V>=100
            ("blue_dark", (100, 150, 10), (130, 255, 80)),  # Тёмно-синий
            ("blue_pale", (100, 30, 100), (130, 80, 255)),
            ("purple", (130, 100, 100), (150, 255, 255)),
            ("pink", (150, 100, 100), (170, 255, 255)),
            ("green", (35, 100, 100), (80, 255, 255)),
            # Белый/светлый (низкая насыщенность, высокая яркость)
            ("white", (0, 0, 200), (180, 50, 255)),
        ]

        regions = []
        seen_centers = set()

        for color_name, lower, upper in color_ranges:
            mask = cv2.inRange(hsv, np.array(lower), np.array(upper))

            # Морфология
            kernel = np.ones((3, 3), np.uint8)
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)

            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

            for c in contours:
                area = cv2.contourArea(c)
                if min_area < area < max_area:
                    x, y, w, h = cv2.boundingRect(c)
                    M = cv2.moments(c)
                    if M['m00'] > 0:
                        cx = int(M['m10'] / M['m00'])
                        cy = int(M['m01'] / M['m00'])

                        # Проверка на дубликаты
                        key = (cx // 20, cy // 20)
                        if key in seen_centers:
                            continue
                        seen_centers.add(key)

                        regions.append({
                            'center': (cx, cy),
                            'bbox': (x, y, w, h),
                            'area': area,
                            'color': color_name,
                            'contour': c
                        })

        return regions

    def solve(self, background_path, template_paths, return_all_permutations=False):
        """
        Решает капчу: фильтрация по цвету + сопоставление по форме

        Args:
            background_path: путь к фоновому изображению
            template_paths: пути к шаблонам
            return_all_permutations: если True, возвращает все возможные перестановки
                                     для низкой уверенности
        """
        background = cv2.imread(str(background_path))
        if background is None:
            raise ValueError(f"Не удалось загрузить: {background_path}")

        bg_name = Path(background_path).stem

        # Загружаем шаблоны и извлекаем их контуры + цвета
        templates = []
        for path in template_paths:
            img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
            if img is None:
                print(f"ВНИМАНИЕ: не удалось загрузить {path}")
                continue
            contour = self.extract_template_contour(img)
            template_color = self.extract_template_color(img)
            if contour is not None:
                templates.append({
                    'name': Path(path).stem,
                    'contour': contour,
                    'image': img,
                    'color': template_color
                })
        print(f"Загружено {len(templates)} шаблонов")
        for tmpl in templates:
            print(f"  {tmpl['name']}: цвет = {tmpl['color']}")

        # Извлекаем регионы
        all_regions = self.extract_color_regions(background)
        print(f"Найдено {len(all_regions)} цветных регионов")

        # Выводим информацию о всех регионах
        for i, r in enumerate(all_regions):
            print(f"  Регион {i+1}: {r['color']} @ ({r['center'][0]}, {r['center'][1]}) area={r['area']}")

        # Фильтруем только по размеру - берём все цвета
        # Фильтруем декоративные (слишком большие > 2000) и слишком маленькие (< 200)
        regions = [r for r in all_regions if 200 < r['area'] < 2000]

        print(f"После фильтрации по размеру (200-2000): {len(regions)} регионов")

        print(f"\nОтбор топ-3 регионов:")

        # Стратегия: берём регионы по группам цветов
        # Группы близких цветов (из каждой группы берём не более 2)
        color_groups = {
            'red': {'red1', 'red2', 'orange'},
            'blue': {'blue', 'cyan', 'blue_pale', 'blue_dark'},
            'pink': {'pink', 'purple'},
            'green': {'green'},
            'white': {'white'}
        }

        # Группируем регионы по цветовым группам
        grouped_regions = {group_name: [] for group_name in color_groups}
        for r in regions:
            for group_name, colors in color_groups.items():
                if r['color'] in colors:
                    grouped_regions[group_name].append(r)
                    break

        # Сортируем внутри каждой группы по площади (большие первыми)
        for group_name in grouped_regions:
            grouped_regions[group_name].sort(key=lambda r: r['area'], reverse=True)

        # Выбираем топ-3: берём по 1 региону из каждой группы (приоритет по цвету)
        group_priority = ['pink', 'red', 'green', 'blue', 'white']

        selected = []
        used_groups = set()

        # Проход 1: по одному региону из каждой группы
        for group_name in group_priority:
            if len(selected) >= 3:
                break
            if grouped_regions[group_name] and group_name not in used_groups:
                selected.append(grouped_regions[group_name][0])
                used_groups.add(group_name)

        # Проход 2: если < 3, берём вторые регионы из групп
        if len(selected) < 3:
            for group_name in group_priority:
                if len(selected) >= 3:
                    break
                if len(grouped_regions[group_name]) > 1:
                    selected.append(grouped_regions[group_name][1])

        # Проход 3: если всё ещё < 3, берём любые оставшиеся
        if len(selected) < 3:
            remaining = [r for r in regions if r not in selected]
            remaining.sort(key=lambda r: r['area'], reverse=True)
            selected.extend(remaining[:3 - len(selected)])

        print(f"  Выбрано {len(selected)} регионов:")
        for i, r in enumerate(selected[:3]):
            print(f"    {i+1}. {r['color']} @ ({r['center'][0]}, {r['center'][1]}) area={r['area']:.0f}")

        top_regions = selected[:3]

        for r in top_regions:
            print(f"  {r['color']} @ ({r['center'][0]}, {r['center'][1]}) area={r['area']:.0f}")

        # УНИВЕРСАЛЬНОЕ сопоставление шаблонов с регионами
        # Используем комбинацию методов: multi-scale TM + shape matching + Hungarian
        print(f"\nУниверсальное сопоставление:")

        n_templates = len(templates)
        n_regions = len(top_regions)

        if n_templates == 0 or n_regions == 0:
            print("  Ошибка: нет шаблонов или регионов!")
            regions = top_regions[:3]
        else:
            # 1. Multi-scale template matching - ищем шаблоны напрямую на фоне
            print("\n  Multi-scale template matching:")
            multiscale_results = []
            for i, tmpl in enumerate(templates):
                loc, score, scale = self.match_template_multiscale(tmpl['image'], background)
                multiscale_results.append({'loc': loc, 'score': score, 'scale': scale})
                if loc:
                    print(f"    {tmpl['name']}: найден @ ({loc[0]}, {loc[1]}) score={score:.3f} scale={scale:.1f}")
                else:
                    print(f"    {tmpl['name']}: не найден")

            # 2. Shape matching scores (контуры)
            shape_scores = np.zeros((n_templates, n_regions))
            print("\n  Shape matching (контуры):")
            for i, tmpl in enumerate(templates):
                for j, region in enumerate(top_regions):
                    score = self.match_template_to_region(tmpl['image'], region, background)
                    shape_scores[i, j] = score
                best_j = np.argmax(shape_scores[i])
                print(f"    {tmpl['name']}: лучший регион #{best_j} ({top_regions[best_j]['color']}) score={shape_scores[i, best_j]:.3f}")

            # 3. Создаём комбинированную матрицу scores
            # Добавляем bonus за близость к multi-scale результату
            combined_scores = shape_scores.copy()

            for i, ms_res in enumerate(multiscale_results):
                if ms_res['loc'] and ms_res['score'] > 0.3:
                    ms_x, ms_y = ms_res['loc']
                    for j, region in enumerate(top_regions):
                        rx, ry = region['center']
                        dist = np.sqrt((ms_x - rx)**2 + (ms_y - ry)**2)
                        # Bonus за близость (max при dist=0, min при dist>50)
                        proximity_bonus = max(0, 1.0 - dist / 50) * ms_res['score'] * 0.5
                        combined_scores[i, j] += proximity_bonus

            # Нормализуем
            if np.max(combined_scores) > 0:
                combined_scores = combined_scores / np.max(combined_scores)

            print("\n  Комбинированные scores:")
            for i, tmpl in enumerate(templates):
                scores_str = ", ".join([f"{top_regions[j]['color']}@({top_regions[j]['center'][0]},{top_regions[j]['center'][1]}):{combined_scores[i,j]:.2f}" for j in range(n_regions)])
                print(f"    {tmpl['name']}: [{scores_str}]")

            # 4. Hungarian algorithm для оптимального назначения
            # Конвертируем в cost matrix (1 - score)
            cost_matrix = 1.0 - combined_scores

            # Pad matrix if needed (make it square)
            max_dim = max(n_templates, n_regions)
            padded_cost = np.ones((max_dim, max_dim))
            padded_cost[:n_templates, :n_regions] = cost_matrix

            # Simple Hungarian implementation (greedy but column-wise)
            assigned_regions = [None] * n_templates
            used_cols = set()

            # Для каждого шаблона находим лучший неиспользованный регион
            # Сортируем шаблоны по максимальному score (уверенные первыми)
            template_order = sorted(range(n_templates),
                                   key=lambda i: np.max(combined_scores[i]),
                                   reverse=True)

            for i in template_order:
                # Находим лучший доступный регион для этого шаблона
                best_j = -1
                best_score = -1
                for j in range(n_regions):
                    if j not in used_cols and combined_scores[i, j] > best_score:
                        best_score = combined_scores[i, j]
                        best_j = j

                if best_j >= 0:
                    assigned_regions[i] = top_regions[best_j]
                    used_cols.add(best_j)

            # Fallback: если остались неназначенные
            remaining_indices = [j for j in range(n_regions) if j not in used_cols]
            for i in range(n_templates):
                if assigned_regions[i] is None and remaining_indices:
                    j = remaining_indices.pop(0)
                    assigned_regions[i] = top_regions[j]

            regions = assigned_regions

            # Вычисляем общую уверенность
            total_confidence = 0
            for i, r in enumerate(assigned_regions):
                if r is not None:
                    j = top_regions.index(r)
                    total_confidence += combined_scores[i, j]
            avg_confidence = total_confidence / n_templates if n_templates > 0 else 0

            print(f"\n  Средняя уверенность: {avg_confidence:.3f}")

            # Если уверенность низкая - можем вернуть все перестановки
            if return_all_permutations and avg_confidence < 0.4:
                print(f"\n  НИЗКАЯ УВЕРЕННОСТЬ! Возвращаем все перестановки.")

        # Вывод финального назначения
        print(f"\nИтоговое назначение:")
        for i, r in enumerate(regions):
            if r:
                print(f"  image{i+1} -> {r['color']} @ ({r['center'][0]}, {r['center'][1]})")

        print(f"\nИтоговый порядок кликов:")
        for i, r in enumerate(regions):
            if r:
                print(f"  {i+1}. {templates[i]['name'] if i < len(templates) else f'region{i}'} -> {r['color']} @ ({r['center'][0]}, {r['center'][1]})")

        # Создаём результаты
        results = {}
        debug_img = background.copy()
        colors_draw = [(0, 255, 0), (255, 0, 0), (0, 0, 255)]
        template_names = [Path(p).stem for p in template_paths]

        for i, name in enumerate(template_names):
            if i < len(regions) and regions[i] is not None:
                region = regions[i]
                cx, cy = region['center']
                x, y, w, h = region['bbox']

                results[name] = {
                    'center': (cx, cy),
                    'top_left': (x, y),
                    'bottom_right': (x + w, y + h),
                    'score': 1.0,
                    'color': region['color']
                }

                color = colors_draw[i % len(colors_draw)]
                cv2.drawContours(debug_img, [region['contour']], -1, color, 2)
                cv2.circle(debug_img, (cx, cy), 5, color, -1)
                cv2.putText(debug_img, name, (x, y - 5),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.4, color, 1)

        cv2.imwrite(str(self.debug_folder / f"simple_matches_{bg_name}.jpg"), debug_img)

        # Если запрошены перестановки - добавляем их
        if return_all_permutations:
            from itertools import permutations as itertools_permutations

            # Формируем список координат
            click_coords = []
            for r in regions:
                if r:
                    click_coords.append(r['center'])

            if len(click_coords) == 3:
                # Генерируем все 6 перестановок
                all_perms = list(itertools_permutations(range(3)))
                results['_permutations'] = [
                    [click_coords[p[0]], click_coords[p[1]], click_coords[p[2]]]
                    for p in all_perms
                ]
                # Сохраняем уверенность (если была вычислена)
                try:
                    results['_confidence'] = avg_confidence
                except NameError:
                    results['_confidence'] = 0.5
                print(f"\nДобавлено {len(all_perms)} перестановок для перебора (уверенность: {results['_confidence']:.3f})")

        return results

    def solve_puzzle(self, background_path, puzzle_path):
        """
        Решает puzzle/slider капчу - находит X смещение для пазла

        Использует комбинацию методов:
        1. Edge-based template matching (Canny)
        2. Grayscale template matching
        3. Контурный анализ для поиска "выреза"

        Returns:
            dict: {'offset_x': int, 'x': int, 'y': int, 'score': float, 'method': str}
        """
        background = cv2.imread(str(background_path))
        puzzle = cv2.imread(str(puzzle_path), cv2.IMREAD_UNCHANGED)

        if background is None or puzzle is None:
            raise ValueError(f"Не удалось загрузить изображения")

        bg_name = Path(background_path).stem

        # Извлекаем маску пазла
        if len(puzzle.shape) == 3 and puzzle.shape[2] == 4:
            puzzle_rgb = puzzle[:, :, :3]
            puzzle_alpha = puzzle[:, :, 3]
            _, puzzle_mask = cv2.threshold(puzzle_alpha, 127, 255, cv2.THRESH_BINARY)
        else:
            puzzle_rgb = puzzle
            puzzle_gray_temp = cv2.cvtColor(puzzle_rgb, cv2.COLOR_BGR2GRAY)
            _, puzzle_mask = cv2.threshold(puzzle_gray_temp, 250, 255, cv2.THRESH_BINARY_INV)

        h, w = puzzle_mask.shape[:2]
        bg_h, bg_w = background.shape[:2]

        print(f"Puzzle: {w}x{h}, Background: {bg_w}x{bg_h}")

        # Сохраняем debug
        cv2.imwrite(str(self.debug_folder / f"puzzle_mask_{bg_name}.png"), puzzle_mask)

        candidates = []

        # === МЕТОД 1: Edge-based template matching ===
        try:
            bg_gray = cv2.cvtColor(background, cv2.COLOR_BGR2GRAY)
            puzzle_gray = cv2.cvtColor(puzzle_rgb, cv2.COLOR_BGR2GRAY)

            # Canny edges
            bg_edges = cv2.Canny(bg_gray, 100, 200)
            puzzle_edges = cv2.Canny(puzzle_gray, 100, 200)

            # Применяем маску к edges пазла
            puzzle_edges_masked = cv2.bitwise_and(puzzle_edges, puzzle_edges, mask=puzzle_mask)

            cv2.imwrite(str(self.debug_folder / f"puzzle_edges_{bg_name}.png"), puzzle_edges_masked)
            cv2.imwrite(str(self.debug_folder / f"bg_edges_{bg_name}.png"), bg_edges)

            # Template matching на edges
            result = cv2.matchTemplate(bg_edges, puzzle_edges_masked, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(result)

            candidates.append({
                'x': max_loc[0],
                'y': max_loc[1],
                'score': max_val,
                'method': 'canny_edges'
            })
            print(f"  Canny edges: x={max_loc[0]}, score={max_val:.3f}")
        except Exception as e:
            print(f"  Canny edges failed: {e}")

        # === МЕТОД 2: Grayscale template matching ===
        try:
            bg_gray = cv2.cvtColor(background, cv2.COLOR_BGR2GRAY)
            puzzle_gray = cv2.cvtColor(puzzle_rgb, cv2.COLOR_BGR2GRAY)

            # Применяем маску и заменяем фон средним цветом
            bg_mean = int(np.mean(bg_gray))
            puzzle_for_match = puzzle_gray.copy()
            puzzle_for_match[puzzle_mask == 0] = bg_mean

            cv2.imwrite(str(self.debug_folder / f"puzzle_for_match_{bg_name}.png"), puzzle_for_match)

            result = cv2.matchTemplate(bg_gray, puzzle_for_match, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(result)

            candidates.append({
                'x': max_loc[0],
                'y': max_loc[1],
                'score': max_val,
                'method': 'grayscale'
            })
            print(f"  Grayscale: x={max_loc[0]}, score={max_val:.3f}")
        except Exception as e:
            print(f"  Grayscale failed: {e}")

        # === МЕТОД 3: Sobel gradient matching ===
        try:
            bg_gray = cv2.cvtColor(background, cv2.COLOR_BGR2GRAY)
            puzzle_gray = cv2.cvtColor(puzzle_rgb, cv2.COLOR_BGR2GRAY)

            # Sobel gradients
            bg_sobel = cv2.Sobel(bg_gray, cv2.CV_64F, 1, 0, ksize=3)
            bg_sobel = np.abs(bg_sobel).astype(np.uint8)

            puzzle_sobel = cv2.Sobel(puzzle_gray, cv2.CV_64F, 1, 0, ksize=3)
            puzzle_sobel = np.abs(puzzle_sobel).astype(np.uint8)
            puzzle_sobel_masked = cv2.bitwise_and(puzzle_sobel, puzzle_sobel, mask=puzzle_mask)

            result = cv2.matchTemplate(bg_sobel, puzzle_sobel_masked, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(result)

            candidates.append({
                'x': max_loc[0],
                'y': max_loc[1],
                'score': max_val,
                'method': 'sobel'
            })
            print(f"  Sobel: x={max_loc[0]}, score={max_val:.3f}")
        except Exception as e:
            print(f"  Sobel failed: {e}")

        # === МЕТОД 4: Contour shape matching (ищем тень по форме) ===
        try:
            bg_gray = cv2.cvtColor(background, cv2.COLOR_BGR2GRAY)

            # Получаем контур пазла
            puzzle_contours, _ = cv2.findContours(puzzle_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if puzzle_contours:
                puzzle_contour = max(puzzle_contours, key=cv2.contourArea)
                puzzle_area = cv2.contourArea(puzzle_contour)

                # Ищем тёмные области на фоне (тень/вырез обычно темнее)
                # Используем несколько порогов (включая низкие для очень тёмных вырезов)
                best_shape_match = None
                best_shape_score = float('inf')

                for thresh_val in [20, 40, 60, 80, 100, 130]:
                    _, dark_mask = cv2.threshold(bg_gray, thresh_val, 255, cv2.THRESH_BINARY_INV)

                    # Морфология
                    kernel = np.ones((3, 3), np.uint8)
                    dark_mask = cv2.morphologyEx(dark_mask, cv2.MORPH_CLOSE, kernel, iterations=2)
                    dark_mask = cv2.morphologyEx(dark_mask, cv2.MORPH_OPEN, kernel, iterations=1)

                    contours, _ = cv2.findContours(dark_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

                    for cnt in contours:
                        area = cv2.contourArea(cnt)
                        # Фильтр по размеру (±70%)
                        if 0.3 * puzzle_area < area < 2.0 * puzzle_area:
                            # Сравниваем форму контура
                            shape_dist = cv2.matchShapes(puzzle_contour, cnt, cv2.CONTOURS_MATCH_I1, 0)

                            if shape_dist < best_shape_score:
                                best_shape_score = shape_dist
                                x, y, cw, ch = cv2.boundingRect(cnt)
                                best_shape_match = {
                                    'x': x,
                                    'y': y,
                                    'contour': cnt,
                                    'thresh': thresh_val
                                }

                if best_shape_match is not None and best_shape_score < 1.0:
                    # Конвертируем shape_dist в score (меньше dist = лучше)
                    score = max(0.3, 1.0 - best_shape_score)
                    candidates.append({
                        'x': best_shape_match['x'],
                        'y': best_shape_match['y'],
                        'score': score,
                        'method': 'contour_shape'
                    })
                    print(f"  Contour shape: x={best_shape_match['x']}, shape_dist={best_shape_score:.3f}, thresh={best_shape_match['thresh']}")

                    # Debug - рисуем найденный контур
                    debug_contour = background.copy()
                    cv2.drawContours(debug_contour, [best_shape_match['contour']], -1, (0, 255, 0), 2)
                    cv2.imwrite(str(self.debug_folder / f"puzzle_contour_match_{bg_name}.png"), debug_contour)

        except Exception as e:
            print(f"  Contour shape failed: {e}")

        # === МЕТОД 5: Поиск по яркости (вырез обычно темнее окружения) ===
        try:
            bg_gray = cv2.cvtColor(background, cv2.COLOR_BGR2GRAY)

            # Локальный контраст - ищем области темнее среднего
            blur = cv2.GaussianBlur(bg_gray, (51, 51), 0)
            diff = cv2.subtract(blur, bg_gray)  # Области темнее локального среднего

            # Threshold
            _, dark_regions = cv2.threshold(diff, 20, 255, cv2.THRESH_BINARY)

            cv2.imwrite(str(self.debug_folder / f"puzzle_dark_diff_{bg_name}.png"), dark_regions)

            # Ищем контуры подходящего размера
            contours, _ = cv2.findContours(dark_regions, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

            puzzle_area = cv2.countNonZero(puzzle_mask)
            best_contour = None
            best_area_diff = float('inf')

            for cnt in contours:
                area = cv2.contourArea(cnt)
                if 0.3 * puzzle_area < area < 2.0 * puzzle_area:
                    area_diff = abs(area - puzzle_area)
                    if area_diff < best_area_diff:
                        best_area_diff = area_diff
                        best_contour = cnt

            if best_contour is not None:
                x, y, cw, ch = cv2.boundingRect(best_contour)
                candidates.append({
                    'x': x,
                    'y': y,
                    'score': 0.4,
                    'method': 'local_dark'
                })
                print(f"  Local dark: x={x}, area_diff={best_area_diff}")
        except Exception as e:
            print(f"  Local dark failed: {e}")

        # === Выбираем лучший результат ===
        if not candidates:
            print("Не удалось найти позицию пазла!")
            return {'offset_x': 0, 'x': 0, 'y': 0, 'score': 0, 'method': 'none'}

        # Особая логика: edge-методы (canny, sobel) более надёжны для поиска вырезов
        edge_methods = ['canny_edges', 'sobel']
        edge_candidates = [c for c in candidates if c['method'] in edge_methods]

        # Если 2 edge-метода согласны (±15px), используем их результат
        if len(edge_candidates) >= 2:
            edge_x_values = [c['x'] for c in edge_candidates]
            if abs(edge_x_values[0] - edge_x_values[1]) < 15:
                # Edge методы согласны!
                avg_x = int(np.mean(edge_x_values))
                avg_y = int(np.mean([c['y'] for c in edge_candidates]))
                avg_score = np.mean([c['score'] for c in edge_candidates])

                # Бустим score за консенсус edge-методов
                boosted_score = min(1.0, avg_score + 0.3)

                best = {
                    'x': avg_x,
                    'y': avg_y,
                    'score': boosted_score,
                    'method': 'edge_consensus'
                }
                print(f"  Edge consensus: x={avg_x} (canny & sobel agree)")
            else:
                # Edge методы не согласны - используем обычную логику
                candidates.sort(key=lambda c: c['score'], reverse=True)
                best = candidates[0]
        else:
            # Сортируем по score (выше = лучше)
            candidates.sort(key=lambda c: c['score'], reverse=True)
            best = candidates[0]

        # Дополнительно: если contour_shape нашёл что-то с хорошим score, предпочитаем его
        contour_candidates = [c for c in candidates if c['method'] == 'contour_shape' and c['score'] > 0.7]
        if contour_candidates:
            best = contour_candidates[0]
            print(f"  Contour shape override: x={best['x']}, score={best['score']:.3f}")

        # Общий консенсус - если много методов согласны
        x_values = [c['x'] for c in candidates if c['score'] > 0.25]
        if len(x_values) >= 3:
            x_median = int(np.median(x_values))
            agreeing = sum(1 for x in x_values if abs(x - x_median) < 20)
            if agreeing >= 3 and abs(best['x'] - x_median) > 30:
                # Много методов согласны, но best сильно отличается
                print(f"  Multi-method consensus override: x={x_median} ({agreeing} methods)")
                best['x'] = x_median

        # Вычисляем offset_x - позиция левого края пазла (не центра!)
        # Для слайдера offset - это сколько пикселей нужно передвинуть
        offset_x = best['x']

        print(f"РЕЗУЛЬТАТ: offset_x={offset_x}, method={best['method']}, score={best['score']:.3f}")

        # Debug image
        debug_img = background.copy()
        cv2.rectangle(debug_img, (best['x'], best['y']),
                     (best['x'] + w, best['y'] + h), (0, 255, 0), 2)
        cv2.circle(debug_img, (offset_x, best['y'] + h // 2), 5, (0, 0, 255), -1)
        cv2.imwrite(str(self.debug_folder / f"puzzle_result_{bg_name}.png"), debug_img)

        return {
            'offset_x': offset_x,
            'x': best['x'],
            'y': best['y'],
            'width': w,
            'height': h,
            'score': best['score'],
            'method': best['method']
        }


def main():
    solver = CaptchaSolverSimple()

    # Тест 1: background.jpg в корне
    bg_path = Path("background.jpg")
    tmpl_paths = [Path("image1.png"), Path("image2.png"), Path("image3.png")]

    if bg_path.exists():
        print("\n" + "=" * 60)
        print("ТЕСТ: background.jpg")
        print("=" * 60)

        results = solver.solve(bg_path, tmpl_paths)

        print("\nКООРДИНАТЫ:")
        for name, data in results.items():
            print(f"  {name}: ({data['center'][0]}, {data['center'][1]}) [{data['color']}]")

    # Тесты из папки threePartCaptcha
    base = Path("threePartCaptcha")
    datasets = [
        ("background1.jpg", ["image11.png", "image12.png", "image13.png"]),
        ("background2.jpg", ["image21.png", "image22.png", "image23.png"]),
        ("background3.jpg", ["image31.png", "image32.png", "image33.png"]),
    ]

    for bg_name, tmpl_names in datasets:
        bg_path = base / bg_name
        if not bg_path.exists():
            continue

        tmpl_paths = [base / name for name in tmpl_names]

        print("\n" + "=" * 60)
        print(f"ТЕСТ: {bg_name}")
        print("=" * 60)

        results = solver.solve(bg_path, tmpl_paths)

        print("\nКООРДИНАТЫ:")
        for name, data in results.items():
            print(f"  {name}: ({data['center'][0]}, {data['center'][1]}) [{data['color']}]")

    # Тесты puzzle капчи
    puzzle_tests = [
        ("puzzle_captcha_bg.png", "puzzle_piece_test.png"),
        ("puzzle_image.jpg", "puzzle_piece.png"),
    ]

    for bg_name, puzzle_name in puzzle_tests:
        bg_path = Path(bg_name)
        puzzle_path = Path(puzzle_name)

        if bg_path.exists() and puzzle_path.exists():
            print("\n" + "=" * 60)
            print(f"PUZZLE ТЕСТ: {bg_name}")
            print("=" * 60)

            result = solver.solve_puzzle(bg_path, puzzle_path)
            print(f"  offset_x: {result['offset_x']}")
            print(f"  position: ({result['x']}, {result['y']})")
            print(f"  method: {result['method']}")
            print(f"  score: {result['score']:.3f}")


if __name__ == "__main__":
    main()
