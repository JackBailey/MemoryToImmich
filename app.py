import os, requests, datetime, tqdm, zipfile, subprocess
from urllib.parse import urlparse
from bs4 import BeautifulSoup
import dotenv
from PIL import Image
import shutil

dotenv.load_dotenv()

html_path = "/home/jack/Downloads/mydata~1765282839590/html/memories_history.html"
outputDir = "./output"
downloadDir = "./downloads"
os.makedirs(outputDir, exist_ok=True)
os.makedirs(downloadDir, exist_ok=True)

with open(html_path, 'r') as file:
    content = file.read()

soup = BeautifulSoup(content, 'html.parser')
tableRows = soup.find_all('tr')

def get_xmp_content(date, location):
    xmp_content = """<?xpacket begin='﻿' id='W5M0MpCehiHzreSzNTczkc9d'?>
<x:xmpmeta xmlns:x='adobe:ns:meta/' x:xmptk='Image::ExifTool 12.70'>
<rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'>"""

    if date:
        xmp_content += f"""
<rdf:Description rdf:about='' xmlns:exif='http://ns.adobe.com/exif/1.0/'>
    <exif:DateTimeOriginal>{date}</exif:DateTimeOriginal>
</rdf:Description>
<rdf:Description rdf:about='' xmlns:photoshop='http://ns.adobe.com/photoshop/1.0/'>
    <photoshop:DateCreated>{date}</photoshop:DateCreated>
</rdf:Description>"""
    
    if location:
        # Assuming location is in "lat, lon" format
        lat, lon = location.split(',')
        xmp_content += f"""
<rdf:Description rdf:about='' xmlns:exif='http://ns.adobe.com/exif/1.0/'>
    <exif:GPSLatitude>{lat.strip()}</exif:GPSLatitude>
    <exif:GPSLongitude>{lon.strip()}</exif:GPSLongitude>
</rdf:Description>"""
    
    xmp_content += """</rdf:RDF>
</x:xmpmeta>
<?xpacket end='w'?>"""

    return xmp_content

files = []

print("Downloading media files...")

with tqdm.trange(len(tableRows)) as progress_bar:
    for index in progress_bar:
        row = tableRows[index]
        if index == 0:
            continue
        
        columns = row.find_all('td')
        dateString = columns[0].get_text().strip()
        date = datetime.datetime.strptime(dateString, '%Y-%m-%d %H:%M:%S %Z').isoformat()
        mediaType = columns[1].get_text().strip()
        location = columns[2].get_text().strip().replace("Latitude, Longitude: ", "")
        downloadLinkOnclick = columns[3].find('a')['onclick'].strip()
        downloadLink = downloadLinkOnclick.split("'")[1]

        headersResponse = requests.head(downloadLink)
        locationHeader = headersResponse.headers.get('Location', '')

        downloadURL = urlparse(locationHeader)
        filename = os.path.basename(downloadURL.path)
        basename = os.path.splitext(filename)[0]

        fileType = "zip" if filename.endswith(".zip") else "file"
        file_exists = False
        dir_exists = False

        file_path = os.path.join(downloadDir, filename)
        dir_path = os.path.join(downloadDir, basename)
    
        if fileType == "zip":
            dir_exists = os.path.exists(dir_path)
        else:
            file_exists = os.path.exists(file_path)

        if not file_exists and not dir_exists:
            response = requests.get(downloadLink)
            if response.status_code == 200:
                with open(file_path, 'wb') as media_file:
                    media_file.write(response.content)
                
                if filename.endswith(".zip"):
                    with zipfile.ZipFile(file_path, 'r') as zip_ref:
                        zip_ref.extractall(dir_path)
                        # Remove the original zip after extraction
                        os.remove(file_path)

        xmp_filename = f"{basename}.xmp" if not filename.endswith(".zip") else f"{basename}-combined.xmp"
        xmp_path = os.path.join(outputDir, xmp_filename)

        xmp_content = get_xmp_content(date, location)
        with open(xmp_path, 'w') as xmp_file:
            xmp_file.write(xmp_content)
        
        if fileType == "zip":
            input_overlay_path = os.path.join(dir_path, f"{basename}-overlay.png")

            if mediaType.lower() == "image":
                input_image_path = os.path.join(dir_path, f"{basename}-main.jpg")
                output_image_path = os.path.join(outputDir, f"{basename}-combined.jpg")
                if os.path.exists(input_image_path) and os.path.exists(input_overlay_path):
                    main_image = Image.open(input_image_path).convert("RGBA")
                    overlay_image = Image.open(input_overlay_path).convert("RGBA")

                    # Resize overlay to match main image dimensions
                    if main_image.size != overlay_image.size:
                        overlay_image = overlay_image.resize(main_image.size, Image.LANCZOS)

                    combined = Image.alpha_composite(main_image, overlay_image)
                    combined = combined.convert("RGB")  # Remove alpha for saving in jpg format
                    combined.save(output_image_path)

            elif mediaType.lower() == "video":
                # Overlay png ontop of mp4 video with ffmpeg
                input_video_path = os.path.join(dir_path, f"{basename}-main.mp4")
                output_video_path = os.path.join(outputDir, f"{basename}-combined.mp4")
                # Adapted from https://github.com/ToTheMax/Snapchat-All-Memories-Downloader/pull/108
                if os.path.exists(input_video_path) and os.path.exists(input_overlay_path):
                    try:
                        subprocess.run(
                            [
                                "ffmpeg", "-y",
                                "-i", str(input_video_path),
                                "-i", str(input_overlay_path),
                                "-filter_complex",
                                (
                                    "[1][0]scale2ref=w=iw:h=ih[overlay][base];"
                                    "[base][overlay]overlay=(W-w)/2:(H-h)/2"
                                ),
                                "-codec:a", "copy",
                                str(output_video_path),
                            ],
                            check=True,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE,
                        )
                    except subprocess.CalledProcessError as e:
                        # If ffmpeg fails, fall back to copying the original main video
                        err_text = None
                        try:
                            err_text = e.stderr.decode(errors='ignore') if getattr(e, 'stderr', None) else None
                        except Exception:
                            err_text = None
                        print(f"ffmpeg overlay merge failed for {basename}, saving main only. {err_text or ''}")
                        shutil.copyfile(input_video_path, output_video_path)
            shutil.rmtree(dir_path)

        else:
            # Just copy the file over if not a zip
            output_path = os.path.join(outputDir, filename)
            shutil.copyfile(file_path, output_path)
            os.remove(file_path)