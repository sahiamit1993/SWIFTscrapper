import aiohttp
import asyncio
from bs4 import BeautifulSoup

BASE_URL = "https://www.theswiftcodes.com"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
}

async def debug():
    async with aiohttp.ClientSession(headers=HEADERS) as session:
        # Check Country List
        print("Checking Country List...")
        async with session.get(f"{BASE_URL}/browse-by-country/") as resp:
            print(f"Index Status: {resp.status}")
            html = await resp.text()
            soup = BeautifulSoup(html, 'html.parser')
            count = 0
            for link in soup.find_all('a', href=True):
                href = link['href']
                if href.startswith(BASE_URL) and href.count('/') == 4:
                     # print(f"Found potential country: {href}")
                     count += 1
            print(f"Total potential countries found: {count}")

        # Check List Page
        country_url = "https://www.theswiftcodes.com/albania/"
        print(f"\nChecking List Page: {country_url}")
        async with session.get(country_url) as resp:
            print(f"Country Status: {resp.status}")
            html = await resp.text()
            soup = BeautifulSoup(html, 'html.parser')
            
            # Print first 10 links to see what we have
            print("First 10 links on page:")
            all_links = soup.find_all('a', href=True)
            for i, link in enumerate(all_links[:10]):
                print(f"{i}: {link['href']}")

            # Check Codes
            print("\nChecking Code Links...")
            code_count = 0
            for link in all_links:
                 href = link['href']
                 if href.startswith(country_url) and href != country_url and 'page/' not in href:
                     print(f"Found potential code: {href}")
                     code_count += 1
                     if code_count > 5: break

if __name__ == "__main__":
    if  str(asyncio.get_event_loop_policy()).find("WindowsSelectorEventLoopPolicy") != -1:
         asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(debug())
