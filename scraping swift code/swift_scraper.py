import aiohttp
import asyncio
from bs4 import BeautifulSoup
import csv
import logging
import argparse
import time
from urllib.parse import urljoin

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("scraper.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

BASE_URL = "https://www.theswiftcodes.com"

class SwiftScraper:
    def __init__(self, concurrency=20, test_mode=False):
        self.semaphore = asyncio.Semaphore(concurrency)
        self.test_mode = test_mode
        self.session = None

    async def get_session(self):
        if self.session is None:
            self.session = aiohttp.ClientSession(headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
            })
        return self.session

    async def close(self):
        if self.session:
            await self.session.close()

    async def fetch(self, url):
        async with self.semaphore:
            try:
                session = await self.get_session()
                async with session.get(url, timeout=30) as response:
                    if response.status == 200:
                        return await response.text()
                    else:
                        logger.warning(f"Failed to fetch {url}: Status {response.status}")
                        return None
            except Exception as e:
                logger.error(f"Error fetching {url}: {e}")
                return None

    async def get_countries(self):
        logger.info("Fetching country list...")
        html = await self.fetch(f"{BASE_URL}/browse-by-country/")
        if not html:
            return []
        
        soup = BeautifulSoup(html, 'html.parser')
        countries = []
        
        for link in soup.find_all('a', href=True):
            href = urljoin(BASE_URL, link['href'])
            text = link.get_text(strip=True)
            # Filter logic: Must start with BASE_URL, deeper structure, not special pages
            excluded_keywords = ['browse-by-country', 'privacy', 'contact', 'about', 'checker', 'local-sites', 'disclaimer', 'policy', 'terms']
            if href.startswith(BASE_URL) and href.count('/') == 4:
                if not any(keyword in href for keyword in excluded_keywords):
                    countries.append({'name': text, 'url': href})
        
        unique_countries = {v['url']: v for v in countries}.values()
        logger.info(f"Found {len(unique_countries)} countries.")
        return list(unique_countries)

    async def get_country_pagination(self, country_url):
        html = await self.fetch(country_url)
        if not html:
            logger.warning(f"Failed to fetch country page: {country_url}")
            return []
        
        soup = BeautifulSoup(html, 'html.parser')
        pages = [country_url]
        
        last_page = 1
        for link in soup.find_all('a', href=True):
            href = urljoin(country_url, link['href'])
            if 'page/' in href and href.startswith(country_url):
                try:
                    parts = href.strip('/').split('/')
                    page_num = int(parts[-1])
                    if page_num > last_page:
                        last_page = page_num
                except ValueError:
                    pass
        
        if last_page > 1:
            for i in range(2, last_page + 1):
                pages.append(f"{country_url}page/{i}/")
        
        logger.info(f"Found {len(pages)} pages for {country_url}")
        return pages

    async def extract_codes_from_list_page(self, url):
        html = await self.fetch(url)
        if not html:
            logger.warning(f"Failed to fetch list page: {url}")
            return []
        
        soup = BeautifulSoup(html, 'html.parser')
        code_urls = []
        
        # Clean base url for comparison (remove page/X/)
        base_list_url = url.split('page/')[0]

        for link in soup.find_all('a', href=True):
            href = urljoin(base_list_url, link['href'])
            
            if href.startswith(base_list_url):
                 parts = href.strip('/').split('/')
                 if len(parts) > 0:
                     code_part = parts[-1]
                     if 8 <= len(code_part) <= 11 and 'page' not in code_part:
                         if href != base_list_url and href != url:
                             code_urls.append(href)
                             
        logger.info(f"Found {len(code_urls)} codes on {url}")
        return list(set(code_urls))

    async def parse_detail_page(self, url):
        html = await self.fetch(url)
        if not html:
            return None
        
        soup = BeautifulSoup(html, 'html.parser')
        
        data = {'url': url}
        
        # We need to extract: Bank Name, SWIFT Code, Country, City, Address
        # Usually these are in a table or definition list.
        
        # Heuristic: Look for table rows
        table = soup.find('table')
        if table:
            for row in table.find_all('tr'):
                cols = row.find_all(['th', 'td'])
                if len(cols) == 2:
                    key = cols[0].get_text(strip=True).replace(':', '')
                    value = cols[1].get_text(strip=True)
                    data[key] = value
        
        # Fallback or additional parsing if table not found or different structure
        # The chunk showed "PMFAUS66 - SWIFT Code Breakdown"
        # Maybe H1 is "SWIFT/BIC Code for [Bank Name]"
        h1 = soup.find('h1')
        if h1:
            title = h1.get_text(strip=True)
            if "SWIFT/BIC Code for" in title:
                data['Bank Name'] = title.split("SWIFT/BIC Code for")[-1].strip()
        
        return data

    async def worker(self, queue, writer):
        while True:
            item = await queue.get()
            try:
                task_type = item['type']
                
                if task_type == 'country':
                    country_url = item['url']
                    pages = await self.get_country_pagination(country_url)
                    if self.test_mode:
                        pages = pages[:1] # Only 1 page in test mode
                        
                    for page in pages:
                        await queue.put({'type': 'list_page', 'url': page})
                    
                elif task_type == 'list_page':
                    page_url = item['url']
                    code_urls = await self.extract_codes_from_list_page(page_url)
                    if self.test_mode:
                        code_urls = code_urls[:5] # Only 5 codes in test mode
                        
                    for code_url in code_urls:
                        await queue.put({'type': 'detail_page', 'url': code_url})
                        
                elif task_type == 'detail_page':
                    url = item['url']
                    details = await self.parse_detail_page(url)
                    if details:
                        # Normalize keys for CSV
                        csv_row = {
                            'Swift Code': details.get('SWIFT Code', details.get('SWIFT code', '')),
                            'Bank Name': details.get('Bank / Institution', details.get('Bank Name', '')),
                            'Country': details.get('Country', ''),
                            'City': details.get('City', ''),
                            'Address': details.get('Address', ''),
                            'Postcode': details.get('Postcode', ''),
                            'Branch': details.get('Branch', ''),
                            'URL': url
                        }
                        writer.writerow(csv_row)
                        logger.info(f"Scraped: {csv_row['Swift Code']}")
                    
            except Exception as e:
                logger.error(f"Error processing {item}: {e}")
            finally:
                queue.task_done()

    async def run(self):
        start_time = time.time()
        
        countries = await self.get_countries()
        if self.test_mode:
            countries = countries[:1] # Only 1 country in test mode
            logger.info("TEST MODE: Limiting to 1 country.")

        queue = asyncio.Queue()
        
        # Output file
        f = open('swift_data.csv', 'w', newline='', encoding='utf-8')
        fieldnames = ['Swift Code', 'Bank Name', 'Country', 'City', 'Address', 'Postcode', 'Branch', 'URL']
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        # Enqueue countries
        for country in countries:
            await queue.put({'type': 'country', 'url': country['url']})

        # Start workers
        workers = []
        for _ in range(20): # 20 workers
            w = asyncio.create_task(self.worker(queue, writer))
            workers.append(w)

        # Wait for queue to be empty
        await queue.join()

        # Cancel workers
        for w in workers:
            w.cancel()
        
        f.close()
        await self.close()
        
        logger.info(f"Finished in {time.time() - start_time:.2f} seconds")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scrape SWIFT codes")
    parser.add_argument("--test", action="store_true", help="Run in test mode (fewer requests)")
    args = parser.parse_args()

    scraper = SwiftScraper(test_mode=args.test)
    if  str(asyncio.get_event_loop_policy()).find("WindowsSelectorEventLoopPolicy") != -1:
         asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    
    asyncio.run(scraper.run())
