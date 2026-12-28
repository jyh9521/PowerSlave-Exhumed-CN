"""Font settings. Sizes are in atlas pixels; line and centre are in screen units (320x240)."""
FONTS = {
    'smallfont': dict(name='smallfont', style='flat', file='NotoSerifSC-VF.ttf', weight=700,
                      scale=1 / 6, em=58, cell=66, width=58, atlas=2048, color=(255, 159, 7),
                      line=7, centre=3.5, narrow='，。：、？！（）'),
    'bigfont': dict(name='bigfont', style='bevel', file='ZCOOLQingKeHuangYou-Regular.ttf',
                    scale=1 / 6, em=84, cell=100, width=75, rim=4.5, atlas=4096, color=(255, 160, 8),
                    line=14, centre=6, narrow='，。：、？！（）'),
}
