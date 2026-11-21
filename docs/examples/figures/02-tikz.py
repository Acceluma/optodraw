# TikZ for LaTeX: \input this file and the figure takes the paper's own font, 89 mm wide with 8 pt labels
tikz = scene.render_tikz(standalone=False, width_mm=89, font_size_pt=8)
print(tikz[:700], "...")
