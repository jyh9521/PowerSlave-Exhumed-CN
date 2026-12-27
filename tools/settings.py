"""Font settings. Sizes are in atlas pixels; line and centre are in screen units (320x240)."""
FONTS = {
    'smallfont': dict(name='smallfont', style='flat', file='NotoSerifSC-VF.ttf', weight=700,
                      scale=0.125, em=78, cell=88, width=78, atlas=2048, color=(255, 159, 7),
                      line=7, centre=3.5, narrow='，。：、？！（）'),
    'bigfont': dict(name='bigfont', style='bevel', file='ZCOOLQingKeHuangYou-Regular.ttf',
                    scale=0.125, em=112, cell=132, width=100, rim=6, atlas=4096, color=(255, 160, 8),
                    line=14, centre=6, narrow='，。：、？！（）'),
}
