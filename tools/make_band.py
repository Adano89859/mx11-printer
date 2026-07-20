from PIL import Image

Image.new("L", (384, 60), color=0).save("band.png")
print("wrote band.png (384x60 solid black)")
