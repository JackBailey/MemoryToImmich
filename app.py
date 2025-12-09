import os, requests, datetime, tqdm, zipfile, subprocess
from urllib.parse import urlparse
from bs4 import BeautifulSoup
import dotenv
from PIL import Image
import shutil

dotenv.load_dotenv()

path = "/Users/jackbailey/Downloads/mydata~1765282839590/html/memories_history.html"
outputDir = "./output"
os.makedirs(outputDir, exist_ok=True)

with open(path, 'r') as file:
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

with tqdm.trange(len(tableRows)) as progress_bar:
    for index in progress_bar:
        row = tableRows[index]
        if index == 0:
            progress_bar.set_description("Skipping header row")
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

        file_exists = os.path.exists(os.path.join(outputDir, filename))
        xmp_filename = f"{basename}.xmp" if not filename.endswith(".zip") else f"{basename}-combined.xmp"
        xmp_exists = os.path.exists(os.path.join(outputDir, f"{basename}.xmp"))

        file_exists = False
        xmp_exists = False

        if not file_exists:
            response = requests.get(downloadLink)
            if response.status_code == 200:
                with open(os.path.join(outputDir, filename), 'wb') as media_file:
                    media_file.write(response.content)
        
        if not xmp_exists:
            xmp_content = get_xmp_content(date, location)

            with open(os.path.join(outputDir, xmp_filename), 'w') as xmp_file:
                xmp_file.write(xmp_content)
        
        if filename.endswith(".zip"):
            with zipfile.ZipFile(os.path.join(outputDir, filename), 'r') as zip_ref:
                zip_ref.extractall(os.path.join(outputDir, basename))
                progress_bar.set_description(f"Extracted zip file: {filename}")
                os.remove(os.path.join(outputDir, filename))
                overlay_image_path = os.path.join(outputDir, basename, f"{basename}-overlay.png")
                if mediaType.lower() == "image":
                    # Add {basename}-overlay.png ontop of {basename}-main.jpg
                    main_image_path = os.path.join(outputDir, basename, f"{basename}-main.jpg")
                    output_image_path = os.path.join(outputDir, f"{basename}-combined.jpg")
                    if os.path.exists(main_image_path) and os.path.exists(overlay_image_path):
                        main_image = Image.open(main_image_path).convert("RGBA")
                        overlay_image = Image.open(overlay_image_path).convert("RGBA")

                        # Resize overlay to match main image dimensions
                        if main_image.size != overlay_image.size:
                            overlay_image = overlay_image.resize(main_image.size, Image.LANCZOS)

                        combined = Image.alpha_composite(main_image, overlay_image)
                        combined = combined.convert("RGB")  # Remove alpha for saving in jpg format
                        combined.save(output_image_path)

                        os.remove(overlay_image_path)
                        progress_bar.set_description(f"Applied overlay to main image for: {basename}")
                    os.remove(main_image_path)
                    os.rmdir(os.path.join(outputDir, basename))
                elif mediaType.lower() == "video":
                    # Overlay png ontop of mp4 video with ffmpeg
                    video_main_path = os.path.join(outputDir, basename, f"{basename}-main.mp4")
                    video_output_path = os.path.join(outputDir, f"{basename}-combined.mp4")
                    # Adapted from https://github.com/ToTheMax/Snapchat-All-Memories-Downloader/pull/108
                    if os.path.exists(video_main_path) and os.path.exists(overlay_image_path):
                        try:
                            subprocess.run(
                                [
                                    "ffmpeg", "-y",
                                    "-i", str(video_main_path),
                                    "-i", str(overlay_image_path),
                                    "-filter_complex",
                                    (
                                        "[1][0]scale2ref=w=iw:h=ih[overlay][base];"
                                        "[base][overlay]overlay=(W-w)/2:(H-h)/2"
                                    ),
                                    "-codec:a", "copy",
                                    str(video_output_path),
                                ],
                                check=True,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                            )
                            progress_bar.set_description(f"Applied overlay to video for: {basename}")
                        except subprocess.CalledProcessError:
                            # If ffmpeg fails, fall back to copying the original main video
                            print(f"ffmpeg overlay merge failed for {basename}, saving main only.")
                            shutil.copyfile(video_main_path, video_output_path)

                        # Clean up extracted files
                        try:
                            os.remove(overlay_image_path)
                        except OSError:
                            pass
                    # remove main and extracted folder regardless
                    try:
                        os.remove(video_main_path)
                    except OSError:
                        pass
                    try:
                        os.rmdir(os.path.join(outputDir, basename))
                    except OSError:
                        pass