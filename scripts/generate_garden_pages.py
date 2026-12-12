"""Regenerate the two continuation scans bundled with the garden example."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / 'static' / 'examples'
FONTS = OUT.parent / 'vendor' / 'liberation'
PAPER = '#fffefa'
INK = '#192c2a'
WIDTH, MARGIN = 1680, 124
PAGES = (
    (
        ('heading', 'Checking the measurements'),
        ('body', 'Use the sketch to find the same beds at every visit. Mark the gate and the path before adding any measurements. A short note beside the sketch can explain which part of the frame was hard to reach.'),
        ('body', 'If an old reading looks wrong, take a fresh measurement before changing your notes. Write the new value beside the old one so you can explain what changed.'),
        ('heading', 'For the next visit'),
        ('body', 'Choose two beds of similar width and decide where to place the tape. To compare the two beds, measure'),
    ),
    (
        ('body', 'both from the inside edge of the frame. Use the same unit for each reading so a change in notation does not look like a change in size.'),
        ('heading', 'Share the results'),
        ('body', 'Add the date and copy your final measurements onto a clean sheet. Leave the field notes with the sketch so another volunteer can repeat the measurements.'),
        ('body', 'Before filing the sheet, check that each number has a unit and each bed has a name. Keep any uncertain readings marked for the next visit.'),
    ),
)


def render(blocks):
    fonts = {
        'heading': ImageFont.truetype(FONTS / 'LiberationSans-Bold.ttf', 54),
        'body': ImageFont.truetype(FONTS / 'LiberationSans-Regular.ttf', 41),
    }
    image = Image.new('RGB', (WIDTH, 2160), PAPER)
    draw = ImageDraw.Draw(image)
    y = MARGIN
    for kind, text in blocks:
        font, line = fonts[kind], ''
        step = 72 if kind == 'heading' else 56
        for word in text.split():
            candidate = f'{line} {word}' if line else word
            if draw.textlength(candidate, font=font) > WIDTH - 2 * MARGIN:
                draw.text((MARGIN, y), line, font=font, fill=INK, anchor='lt')
                y += step
                line = word
            else:
                line = candidate
        draw.text((MARGIN, y), line, font=font, fill=INK, anchor='lt')
        y += step + (16 if kind == 'heading' else 36)
    return image.crop((0, 0, WIDTH, y + MARGIN - 36))


if __name__ == '__main__':
    for number, blocks in enumerate(PAGES, 2):
        render(blocks).save(OUT / f'structure-demo-en-{number}.png', optimize=True)
