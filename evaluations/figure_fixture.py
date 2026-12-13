"""Synthetic paper used by the figure/table acceptance tests and ablation."""

import pymupdf

PROSE = "Only the adaptive controller uses a warm-up phase."
TREND = "The blue curve starts to decrease after 6 s."


def paper_pdf():
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((60, 60), "Adaptive control of a synthetic benchmark", fontsize=17)
        page.insert_text((60, 98), "We compared two controllers under the same load profile.")
        page.insert_text((60, 119), PROSE)
        page.insert_text((60, 180), "Table 2. Controller measurements on the benchmark.")
        xs = [60, 185, 310, 435]
        ys = [195, 222, 249, 276, 303]
        for y in ys:
            page.draw_line((xs[0], y), (xs[-1], y))
        for x in xs:
            page.draw_line((x, ys[1] if x == xs[2] else ys[0]), (x, ys[-1]))
        for index, row in enumerate(
            [
                ("Controller", "Measurements"),
                ("Method", "Success rate (%)", "Latency (ms)"),
                ("Adaptive", "91.5", "24"),
                ("Static", "73.2", "18"),
            ]
        ):
            for x, label in zip(xs, row):
                page.insert_text((x + 8, ys[index] + 18), label)

        curve = document.new_page()
        curve.draw_polyline([(90, 410), (90, 185), (90, 410), (465, 410)])
        curve.draw_polyline(
            [(90, 370), (175, 310), (270, 235), (350, 260), (450, 350)],
            color=(0, 0, 1),
        )
        for seconds in (0, 3, 6, 9, 12):
            x = 90 + 30 * seconds
            curve.draw_line((x, 410), (x, 416))
            curve.insert_text((x - 4, 428), str(seconds))
        curve.insert_text((245, 444), "Time (s)")
        curve.insert_text((315, 210), "Adaptive")
        curve.insert_text((90, 468), "Figure 3. Response to the synthetic load sweep.")
        curve.draw_rect((15, 10, 35, 17), fill=(0, 0, 0))

        scanned = document.new_page()
        bounds = pymupdf.Rect(65, 100, 500, 335)
        image = document[1].get_pixmap(clip=pymupdf.Rect(75, 175, 475, 450))
        scanned.insert_image(bounds, pixmap=image)
        scanned.insert_text((65, 355), "Figure 3. Response to the synthetic load sweep.")
        raster_table = pymupdf.Rect(65, 435, 500, 605)
        scanned.insert_text((65, 420), "Table 4. Scanned auxiliary results.")
        scanned.insert_image(
            raster_table, pixmap=document[0].get_pixmap(clip=pymupdf.Rect(52, 187, 442, 310))
        )

        # Separate raster-only page exercises the scanner fallback.
        scan_only = document.new_page()
        scan_only.insert_image(scan_only.rect, pixmap=image)
        return document.tobytes()
