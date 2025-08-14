from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.keys import Keys
import pandas as pd
import time
import logging
import os
import requests
from pathlib import Path
import re
from datetime import datetime

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('ura_downloader.log'),
        logging.StreamHandler()
    ]
)

class XPaths:
    """XPath constants for URA website elements"""
    SEARCH_BOX = '//*[@id="us-s-txt"]'
    SEARCH_SUGGESTIONS = "//ul[contains(@class, 'suggestions-list')]//li"
    PROJECT_CARDS = "//div[contains(@class, 'project-card')] | //a[contains(@class, 'project-link')]"
    TENDER_RESULTS_LINK = "//a[contains(text(), 'Tender Results') or contains(text(), 'Award') or contains(@href, '.pdf')]"
    CLOSE_BUTTON = "//a[contains(@class, 'close')] | //button[contains(@class, 'close')] | //*[@class='close'] | //span[contains(@class, 'close')]"
    DATE_OF_AWARD = "//text()[contains(., 'DATE OF AWARD')]/following-sibling::* | //*[contains(text(), 'DATE OF AWARD')]/following-sibling::* | //*[contains(text(), 'Date of Award')]/following-sibling::*"
    PROJECT_INFO_PANEL = "//div[contains(@class, 'project-info') or contains(@class, 'project-details') or contains(@class, 'info-panel')]"

def setup_driver():
    """Set up Chrome driver with conservative settings"""
    chrome_options = Options()
    chrome_options.add_argument('--start-maximized')
    chrome_options.add_argument('--disable-notifications')
    chrome_options.add_argument('--no-sandbox')
    chrome_options.add_argument('--disable-dev-shm-usage')
    
    try:
        driver = webdriver.Chrome(options=chrome_options)
        driver.implicitly_wait(10)
        logging.info("Chrome driver setup complete")
        return driver
    except Exception:
        try:
            from webdriver_manager.chrome import ChromeDriverManager
            from selenium.webdriver.chrome.service import Service
            
            driver_path = ChromeDriverManager().install()
            service = Service(driver_path)
            driver = webdriver.Chrome(service=service, options=chrome_options)
            driver.implicitly_wait(10)
            logging.info("Using Chrome driver from webdriver-manager")
            return driver
        except Exception as e:
            logging.error(f"Error setting up Chrome driver: {e}")
            raise

def create_filename_from_location_and_date(location, date_award):
    """Create filename including both location and date to handle multiple tenders"""
    # Clean location
    clean_location = re.sub(r'[^\w\s-]', '', location)
    clean_location = re.sub(r'\s+', '', clean_location.strip()).lower()
    
    # Clean date
    clean_date = re.sub(r'[^\w\s-]', '', date_award)
    clean_date = re.sub(r'\s+', '-', clean_date.strip()).lower()
    
    return f"{clean_location}_{clean_date}.pdf"

def get_already_downloaded_projects(download_folder, projects_df):
    """Get list of projects that already have PDFs downloaded (checks both location AND date)"""
    existing_pdfs = set()
    
    if download_folder.exists():
        pdf_files = list(download_folder.glob("*.pdf"))
        
        for pdf_file in pdf_files:
            # Parse location and date from filename
            filename_parts = pdf_file.stem.split('_')
            if len(filename_parts) >= 2:
                # Extract location and date from filename
                for index, row in projects_df.iterrows():
                    location = row['Location']
                    date_award = row['Date of Award']
                    expected_filename = create_filename_from_location_and_date(location, date_award)
                    
                    if pdf_file.name == expected_filename:
                        # Store as tuple (location, date) to handle multiple dates per location
                        existing_pdfs.add((location, date_award))
                        break
    
    return existing_pdfs

def parse_date(date_str):
    """Parse date string to a standardized format for comparison"""
    if not date_str:
        return None
    
    # Common date formats to try
    date_formats = [
        '%d-%b-%y',      # 21-Jan-25
        '%d-%b-%Y',      # 21-Jan-2025
        '%d %B %Y',      # 17 November 2015
        '%d %b %Y',      # 17 Nov 2015
        '%Y-%m-%d',      # 2025-01-21
        '%d/%m/%Y',      # 21/01/2025
        '%m/%d/%Y',      # 01/21/2025
    ]
    
    for fmt in date_formats:
        try:
            return datetime.strptime(date_str.strip(), fmt)
        except:
            continue
    
    return None

def get_project_date_from_page(driver):
    """Extract the date of award from the current project page"""
    try:
        # Look for date in the project information panel
        page_text = driver.page_source
        
        # Try to find date patterns in the page
        date_patterns = [
            r'DATE OF AWARD[:\s]*([0-9]{1,2}[\s\-]+[A-Za-z]+[\s\-]+[0-9]{2,4})',
            r'Date of Award[:\s]*([0-9]{1,2}[\s\-]+[A-Za-z]+[\s\-]+[0-9]{2,4})',
            r'AWARD[:\s]*([0-9]{1,2}[\s\-]+[A-Za-z]+[\s\-]+[0-9]{2,4})',
        ]
        
        for pattern in date_patterns:
            matches = re.findall(pattern, page_text, re.IGNORECASE)
            if matches:
                # Return the first match found
                date_found = matches[0].strip()
                # Normalize the date format
                date_found = re.sub(r'\s+', '-', date_found)
                return date_found
        
        # Alternative: try to find specific date elements
        try:
            date_elements = driver.find_elements(By.XPATH, "//*[contains(text(), 'November') or contains(text(), 'January') or contains(text(), 'February') or contains(text(), 'March') or contains(text(), 'April') or contains(text(), 'May') or contains(text(), 'June') or contains(text(), 'July') or contains(text(), 'August') or contains(text(), 'September') or contains(text(), 'October') or contains(text(), 'December') or contains(text(), 'Nov') or contains(text(), 'Jan') or contains(text(), 'Feb') or contains(text(), 'Mar') or contains(text(), 'Apr') or contains(text(), 'Jun') or contains(text(), 'Jul') or contains(text(), 'Aug') or contains(text(), 'Sep') or contains(text(), 'Oct') or contains(text(), 'Dec')]")
            for element in date_elements:
                text = element.text.strip()
                # Check if this looks like a date
                if re.search(r'[0-9]{1,2}[\s\-]+[A-Za-z]+[\s\-]+[0-9]{2,4}', text):
                    date_match = re.search(r'([0-9]{1,2}[\s\-]+[A-Za-z]+[\s\-]+[0-9]{2,4})', text)
                    if date_match:
                        date_found = date_match.group(1)
                        date_found = re.sub(r'\s+', '-', date_found)
                        return date_found
        except:
            pass
        
        return None
        
    except Exception as e:
        logging.debug(f"Error extracting date from page: {e}")
        return None

def dates_match(expected_date, found_date):
    """Compare two date strings to see if they represent the same date"""
    if not expected_date or not found_date:
        return False
    
    # Parse both dates
    expected_parsed = parse_date(expected_date)
    found_parsed = parse_date(found_date)
    
    if expected_parsed and found_parsed:
        return expected_parsed.date() == found_parsed.date()
    
    # Fallback: normalize and compare strings
    # Convert both to a standard format for comparison
    expected_normalized = re.sub(r'[\s\-]+', '-', expected_date.strip().lower())
    found_normalized = re.sub(r'[\s\-]+', '-', found_date.strip().lower())
    
    # Try to match with flexible formatting
    # Handle cases like "17-Dec-12" vs "17-December-2012"
    expected_parts = expected_normalized.split('-')
    found_parts = found_normalized.split('-')
    
    if len(expected_parts) >= 3 and len(found_parts) >= 3:
        # Compare day
        if expected_parts[0] != found_parts[0]:
            return False
        
        # Compare month (handle abbreviations)
        exp_month = expected_parts[1][:3]
        found_month = found_parts[1][:3]
        if exp_month != found_month:
            return False
        
        # Compare year (handle 2-digit vs 4-digit)
        exp_year = expected_parts[2]
        found_year = found_parts[2]
        if len(exp_year) == 2:
            exp_year = "20" + exp_year if int(exp_year) < 50 else "19" + exp_year
        if len(found_year) == 2:
            found_year = "20" + found_year if int(found_year) < 50 else "19" + found_year
        
        return exp_year[-2:] == found_year[-2:] or exp_year == found_year
    
    return False

def find_and_click_correct_project(driver, project_name, expected_date):
    """Find and click on the correct project matching BOTH name AND date"""
    try:
        # Specific XPaths for search results 1-10
        result_xpaths = [
            "/html/body/div[6]/div[2]/div/a[1]/div[2]",  # Result 1
            "/html/body/div[6]/div[2]/div/a[2]/div[2]",  # Result 2
            "/html/body/div[6]/div[2]/div/a[3]/div[2]",  # Result 3
            "/html/body/div[6]/div[2]/div/a[4]/div[2]",  # Result 4
            "/html/body/div[6]/div[2]/div/a[5]/div[2]",  # Result 5
            "/html/body/div[6]/div[2]/div/a[6]/div[2]",  # Result 6
            "/html/body/div[6]/div[2]/div/a[7]/div[2]",  # Result 7
            "/html/body/div[6]/div[2]/div/a[8]/div[2]",  # Result 8
            "/html/body/div[6]/div[2]/div/a[9]/div[2]",  # Result 9
            "/html/body/div[6]/div[2]/div/a[10]/div[2]"  # Result 10
        ]
        
        logging.info(f"Searching for: {project_name} with date {expected_date}")
        
        # Try each result
        for i, xpath in enumerate(result_xpaths):
            try:
                logging.info(f"Checking search result {i+1}")
                
                # Check if this result exists
                try:
                    result_element = driver.find_element(By.XPATH, xpath)
                except:
                    logging.info(f"No more results after {i} attempts")
                    break
                
                # Click the result
                driver.execute_script("arguments[0].scrollIntoView(true);", result_element)
                time.sleep(0.5)
                result_element.click()
                time.sleep(2)
                
                # Extract date from the opened project page
                found_date = get_project_date_from_page(driver)
                logging.info(f"Result {i+1}: Expected date: {expected_date}, Found date: {found_date}")
                
                if found_date and dates_match(expected_date, found_date):
                    logging.info(f"✓ DATE MATCH! Found correct project in result {i+1}")
                    return True
                else:
                    logging.info(f"✗ Date mismatch in result {i+1}. Checking next result...")
                    
                    # Go back to search results
                    try:
                        # First try to close popup
                        close_button = driver.find_element(By.XPATH, XPaths.CLOSE_BUTTON)
                        close_button.click()
                        time.sleep(0.5)
                    except:
                        # If no close button, try pressing Escape
                        try:
                            driver.find_element(By.TAG_NAME, 'body').send_keys(Keys.ESCAPE)
                            time.sleep(0.5)
                        except:
                            pass
                    
                    # Re-perform the search to get back to results
                    logging.info(f"Returning to search results...")
                    try:
                        search_box = WebDriverWait(driver, 5).until(
                            EC.element_to_be_clickable((By.XPATH, XPaths.SEARCH_BOX))
                        )
                        search_box.clear()
                        search_box.send_keys(project_name)
                        time.sleep(1)
                        search_box.send_keys(Keys.RETURN)
                        time.sleep(2)
                    except Exception as e:
                        logging.error(f"Failed to return to search results: {e}")
                        break
                
            except Exception as e:
                logging.debug(f"Error with result {i+1}: {e}")
                continue
        
        logging.error(f"No matching date found for: {project_name} (expected: {expected_date})")
        return False
        
    except Exception as e:
        logging.error(f"Error in find_and_click_correct_project: {e}")
        return False

def search_for_project(driver, project_name, expected_date):
    """Search for a project on the URA website and verify date match"""
    try:
        driver.get("https://eservice.ura.gov.sg/maps/?service=GLSRELEASE")
        time.sleep(3)
        
        search_box = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, XPaths.SEARCH_BOX))
        )
        search_box.clear()
        search_box.send_keys(project_name)
        time.sleep(1.5)
        
        # Press Enter to get results
        search_box.send_keys(Keys.RETURN)
        time.sleep(2)
        
        return find_and_click_correct_project(driver, project_name, expected_date)
        
    except Exception as e:
        logging.error(f"Error searching for project: {e}")
        return False

def download_pdf(driver, project_location, date_award, download_folder):
    """Download the tender results PDF for a specific project and date"""
    try:
        tender_results_link = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, XPaths.TENDER_RESULTS_LINK))
        )
        pdf_url = tender_results_link.get_attribute('href')
        
        if not pdf_url.startswith('http'):
            pdf_url = 'https://www.ura.gov.sg' + pdf_url
        
        logging.info(f"Found PDF URL: {pdf_url}")
        
        # Download PDF
        response = requests.get(pdf_url, timeout=30)
        response.raise_for_status()
        
        # Create filename with both location and date
        filename = create_filename_from_location_and_date(project_location, date_award)
        file_path = download_folder / filename
        
        # Save PDF
        with open(file_path, 'wb') as f:
            f.write(response.content)
        
        logging.info(f"Downloaded PDF: {file_path}")
        return True
        
    except Exception as e:
        logging.error(f"Error downloading PDF: {e}")
        return False

def close_popup(driver):
    """Close any popup windows"""
    try:
        close_button = driver.find_element(By.XPATH, XPaths.CLOSE_BUTTON)
        close_button.click()
        time.sleep(1)
    except:
        pass

def process_project(driver, project_info, download_folder):
    """Process a single project and download its PDF"""
    project_name = project_info.get('Location', '')
    date_award = project_info.get('Date of Award', '')
    
    logging.info(f"\nProcessing: {project_name} | Date: {date_award}")
    
    if search_for_project(driver, project_name, date_award):
        success = download_pdf(driver, project_name, date_award, download_folder)
        close_popup(driver)
        return success
    else:
        logging.error(f"Could not find matching project: {project_name} with date {date_award}")
        return False

def main():
    """Main function to download PDFs for all projects"""
    # Get script directory for relative paths
    script_dir = Path(__file__).parent
    
    # Configuration - all paths relative to script location
    project_list_path = script_dir / "projectlist.csv"
    download_folder = script_dir / "downloads"
    
    # Create download folder if it doesn't exist
    download_folder.mkdir(exist_ok=True)
    
    try:
        # Load project list
        if not project_list_path.exists():
            logging.error(f"Project list not found: {project_list_path}")
            return
        
        df = pd.read_csv(project_list_path)
        logging.info(f"Loaded {len(df)} projects from project list")
        
        # Check what's already downloaded (now checks both location AND date)
        already_downloaded = get_already_downloaded_projects(download_folder, df)
        logging.info(f"Already downloaded: {len(already_downloaded)} project+date combinations")
        
        # Filter to only projects that need downloading
        projects_to_download = []
        for index, project in df.iterrows():
            project_tuple = (project['Location'], project['Date of Award'])
            if project_tuple not in already_downloaded:
                projects_to_download.append(project)
            else:
                logging.debug(f"SKIP: {project['Location']} ({project['Date of Award']}) - already downloaded")
        
        if not projects_to_download:
            logging.info("All projects already downloaded! No new downloads needed.")
            return
        
        logging.info(f"Need to download: {len(projects_to_download)} project+date combinations")
        
        # Setup driver
        driver = setup_driver()
        
        try:
            successful_downloads = 0
            failed_downloads = 0
            
            for i, project in enumerate(projects_to_download):
                if process_project(driver, project, download_folder):
                    successful_downloads += 1
                else:
                    failed_downloads += 1
                
                # Small delay between projects
                time.sleep(2)
                
                # Progress update every 5 projects
                if (i + 1) % 5 == 0:
                    logging.info(f"Progress: {i + 1}/{len(projects_to_download)} - Success: {successful_downloads}, Failed: {failed_downloads}")
            
            logging.info(f"\n" + "=" * 60)
            logging.info(f"DOWNLOAD COMPLETE!")
            logging.info(f"Successful: {successful_downloads}")
            logging.info(f"Failed: {failed_downloads}")
            logging.info(f"Total PDFs in folder: {len(list(download_folder.glob('*.pdf')))}")
            logging.info("=" * 60)
            
        finally:
            driver.quit()
        
    except Exception as e:
        logging.error(f"Error in main function: {e}")
        if 'driver' in locals():
            driver.quit()

if __name__ == "__main__":
    main()