# Milo 桌宠立绘

Milo 共有三张透明 PNG，每张 1254 × 1254 像素。每格 627 × 627 像素，按从左到右、从上到下的顺序排列待机、互动、工作和小憩。渲染器和窗口点击区域使用相同的分格方式。

| 素材 | 用途 |
| --- | --- |
| [milo.png](milo.png) | 原版黑金御姐，保留原图 |
| [snow.png](snow.png) | 白毛甜妹随状态换装，四套衣服各一格 |
| [snow-tech.png](snow-tech.png) | 白毛甜妹锁定科技装，四格保留同一套耳机和外套 |

白毛版通过内置图像生成工具的图片编辑模式制作，两次均启用透明背景。第一步以选定的深蓝底四联试衣图为参考生成透明立绘。第二步以第一步的透明立绘为参考，统一四格的科技装。以下为两次生成时使用的提示词。

## 随状态换装

```text
Use case: background-extraction. Image 1 is the edit target, our approved original anime chibi desktop companion sprite atlas. A precise production background removal, NOT a redesign. REMOVE ONLY the flat dark navy blue backdrop across this entire image, including the gaps between hair curls. Replace it with perfectly clear alpha transparency. Keep the four full original characters in their existing positions. Preserve all existing proportions, contours, costumes, poses, eyes, warm peach irises, white hair, white bows, highlight colors, stars, golden orbit balls and the floating holographic tablet as faithfully as possible. Do not touch the interior white areas, face, dress, hair or shoes; those must remain opaque. Preserve clean antialiased edges without navy fringes, NO white sticker border. No drop shadow, no painted backdrop, no texture, no fake checkerboard, no text. This is a single TRANSPARENT PNG game sprite sheet divided into four equal square quadrants in two rows and two columns. Top left white dress and bow, top right knit sweater and hat winking, bottom left white headphones tech outfit with tablet thinking, bottom right bunny hood sleeping. Keep ALL four full figures without cropping and keep the silhouette of each in its own quadrant, including the tuft, feet, hair, and props. Do not add anything. Real alpha around each character.
```

## 锁定科技装

```text
Use case: precise-object-edit. Image 1 is our OWN finished transparent 2-by-2 sprite atlas of original white-haired anime desktop pet Milo. Make a second production-ready 2x2 transparent sprite atlas for the locked costume setting. Precisely ONE design change: dress ALL FOUR sprites in the EXACT SAME white futuristic headphones and white sci-fi jacket costume worn by the BOTTOM LEFT sprite of Image 1. Top left, top right, bottom left and bottom right ALL wear the bottom left white over-ear headphones with little gold star emblems and glowing rings at both ears, ivory-white zipped short jacket with high collar and white hood down, fitted white utility cuffs, side straps with tiny gold clasps, white pleated skirt, opaque white tights, chunky white athletic shoes with little gold accents. Keep the white twin braids and the X-shaped gold hairpins. NO big bows, NO knit hats, NO bunny ears, NO other outfits. Keep each pose's head position, face, eyes, expressions, white hair, slight curls and hair tuft, tiny hands, limbs, props, and scale the same as in Image 1. Keep her adorable sweetness. Keep the same luxurious sharp Japanese 2D cel shading. No background.
Top left looks directly at us with both eyes open, smiling sweetly with the glowing gold star planet above her upturned palm, no tablet. Top right remains playfully winking with one eye open, victory sign next to her cheek, star planet floating on her right, no tablet. Bottom left keep EXACTLY as supplied: both eyes open, fingertip to chin, tiny 'o' mouth, gold hologram tablet and star planet. Bottom right closed eyes peaceful sleepy pose hugging the tiny glowing golden planet in both hands against her cheek, STILL wearing the white headphones and futuristic white jacket, NO tablet.
Keep the exact same square canvas split into four equal square cells. Four full-body separate sprites, one sprite inside each square. Center the sprites at 25% 25%, 75% 25%, 25% 75%, and 75% 75%. Leave a narrow but entirely transparent margin on all four sides of EACH tile, including above tuft, under shoes and around hair and props. No overlapping edges or cropped parts. Genuine transparent alpha as in source. No shadows on ground, no writing, no watermarks, no panel borders, no backgrounds.
```

## 更换原画时的校准

生成结果可能有细小偏移。更换立绘后，要在 [snow.js](snow.js) 核对眼睑、虹膜和发束的局部坐标，再在 [pet.css](pet.css) 核对耳机、光球和全息屏的发光位置。眼睛和头发由 [pet.js](pet.js) 驱动，换装状态由 [window.py](../window.py) 管理。
