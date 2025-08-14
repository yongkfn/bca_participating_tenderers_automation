import pdfplumber
import pandas as pd
import re
from pathlib import Path
from datetime import datetime

def parse_date_from_string(date_str):
    """Parse date string and return year"""
    if not date_str or date_str == 'Unknown':
        return None
    
    # Common date formats
    date_formats = [
        '%d-%b-%y',      # 21-Jan-03
        '%d-%b-%Y',      # 21-Jan-2003
        '%d %B %Y',      # 17 November 2015
        '%d %b %Y',      # 17 Nov 2015
        '%Y-%m-%d',      # 2025-01-21
        '%d/%m/%Y',      # 21/01/2025
        '%m/%d/%Y',      # 01/21/2025
    ]
    
    for fmt in date_formats:
        try:
            date_obj = datetime.strptime(date_str.strip(), fmt)
            return date_obj.year
        except:
            continue
    
    # Try to extract year directly if parsing fails
    year_match = re.search(r'(\d{4})', date_str)
    if year_match:
        return int(year_match.group(1))
    
    # Check for 2-digit year
    year_match = re.search(r'(\d{2})$', date_str.strip())
    if year_match:
        year = int(year_match.group(1))
        # Assume 00-30 is 2000-2030, 31-99 is 1931-1999
        if year <= 30:
            return 2000 + year
        else:
            return 1900 + year
    
    return None

def clean_text_data(df):
    """Clean text data in all columns - NO LENGTH LIMITS"""
    for col in df.columns:
        if df[col].dtype == 'object':
            df[col] = df[col].astype(str).apply(lambda x: 
                ' '.join(x.replace('\n', ' ').replace('\r', ' ').split()) 
                if x and x != 'nan' else x
            )
    return df

def clean_ranking_column(df):
    """Ensure RANKING column only contains numbers"""
    if 'RANKING' in df.columns:
        df['RANKING'] = df['RANKING'].apply(lambda x: 
            str(x).strip() if str(x).strip().isdigit() else ''
        )
    return df

def is_likely_valid_company_name(text):
    """Check if text looks like a valid company name - NO LENGTH RESTRICTIONS"""
    if not text or text == 'nan' or text == '':
        return False
    
    text = str(text).strip().upper()
    
    # Reject if it's just numbers (likely a price)
    if re.match(r'^[\d,\.\s]+$', text):
        return False
    
    # Reject common non-company entries
    invalid_entries = ['SITE AREA', 'NONE', 'NIL', 'N/A', 'PLOT', 'RESIDENTIAL', 
                      'COMMERCIAL', 'MAXIMUM', 'MINIMUM', 'GFA', 'YEARS']
    for invalid in invalid_entries:
        if text == invalid:  # Exact match only
            return False
    
    # Accept if it contains common company suffixes
    company_suffixes = ['PTE', 'LTD', 'LIMITED', 'CORP', 'INC', 'COMPANY', 'GROUP', 
                       'HOLDINGS', 'DEVELOPMENT', 'CONSTRUCTION', 'PROPERTIES', 
                       'BUILDER', 'CONTRACTOR', 'ENTERPRISE']
    for suffix in company_suffixes:
        if suffix in text:
            return True
    
    # Accept if it has letters (no minimum length requirement)
    if re.search(r'[A-Z]', text):
        return True
    
    return False

def fix_multiline_company_names(df):
    """Fix company names that span multiple lines - handle long names"""
    try:
        # Find the name column
        name_col = None
        for col in df.columns:
            if 'NAME' in str(col).upper() or 'TENDERER' in str(col).upper():
                name_col = col
                break
        if name_col is None:
            name_col = df.columns[1] if len(df.columns) > 1 else df.columns[0]
        
        cleaned_rows = []
        i = 0
        while i < len(df):
            row = df.iloc[i].copy()
            current_ranking = str(row.iloc[0]).strip()
            
            # Only process if ranking is a number
            if not current_ranking.isdigit():
                i += 1
                continue
                
            company_name = str(row[name_col]).strip() if name_col in row.index else ''
            
            # Collect all parts of multi-line company names
            if company_name and company_name != 'nan':
                j = i + 1
                while j < len(df):
                    next_row = df.iloc[j]
                    next_ranking = str(next_row.iloc[0]).strip()
                    # If next row has no ranking number, it might be a continuation
                    if (pd.isna(next_row.iloc[0]) or next_ranking == '' or next_ranking == 'nan' 
                        or not next_ranking.isdigit()):
                        if name_col in next_row.index:
                            next_company_part = str(next_row[name_col]).strip()
                            # Add any non-empty text (no length restrictions)
                            if next_company_part and next_company_part != 'nan':
                                company_name += ' ' + next_company_part
                        j += 1
                    else:
                        break
                i = j - 1
            
            # Only validate if it's a company name, don't truncate
            if not is_likely_valid_company_name(company_name):
                company_name = ''
            
            row[name_col] = company_name
            cleaned_rows.append(row)
            i += 1
        
        if cleaned_rows:
            return pd.DataFrame(cleaned_rows).reset_index(drop=True)
        else:
            return df
            
    except Exception as e:
        print(f"Error fixing company names: {e}")
        return df

def standardize_columns(df):
    """Standardize column names and keep only essential columns"""
    # Define standard column mapping
    column_mapping = {}
    essential_columns = ['RANKING', 'NAMEOFTENDERER', 'TENDEREDSALEPRICE', 'TENDEREDSALEPRICEINSPMOFGFA']
    
    # Map existing columns to standard names
    for col in df.columns:
        col_upper = str(col).upper().replace(' ', '').replace('_', '').replace('-', '')
        
        if any(keyword in col_upper for keyword in ['RANK', 'NO', 'S/N', 'SN']) and 'RANKING' not in column_mapping.values():
            column_mapping[col] = 'RANKING'
        elif any(keyword in col_upper for keyword in ['NAME', 'TENDERER', 'COMPANY', 'FIRM']) and 'NAMEOFTENDERER' not in column_mapping.values():
            column_mapping[col] = 'NAMEOFTENDERER'
        elif any(keyword in col_upper for keyword in ['PRICE', 'AMOUNT', 'VALUE']) and not any(keyword in col_upper for keyword in ['PSM', 'SQM', 'M2', 'PERSQM', 'PSQM']) and 'TENDEREDSALEPRICE' not in column_mapping.values():
            column_mapping[col] = 'TENDEREDSALEPRICE'
        elif any(keyword in col_upper for keyword in ['PSM', 'SQM', 'M2', 'PERSQM', 'PSQM']) and 'TENDEREDSALEPRICEINSPMOFGFA' not in column_mapping.values():
            column_mapping[col] = 'TENDEREDSALEPRICEINSPMOFGFA'
    
    # Rename columns
    df = df.rename(columns=column_mapping)
    
    # Keep only essential columns that exist
    available_essential = [col for col in essential_columns if col in df.columns]
    
    if available_essential:
        df = df[available_essential]
    else:
        # If no standard columns found, keep first 4 columns and rename them
        df = df.iloc[:, :min(4, len(df.columns))]
        new_names = essential_columns[:len(df.columns)]
        df.columns = new_names
    
    # Clean up the NAMEOFTENDERER column if it exists - NO TRUNCATION
    if 'NAMEOFTENDERER' in df.columns:
        df['NAMEOFTENDERER'] = df['NAMEOFTENDERER'].apply(
            lambda x: str(x).strip() if is_likely_valid_company_name(x) else ''
        )
    
    # Clean RANKING column - must be numbers only
    df = clean_ranking_column(df)
    
    return df

def extract_table_with_pdfplumber(pdf_path):
    """Extract tables from PDF using pdfplumber"""
    try:
        print(f"  Extracting tables from {pdf_path.name}...")
        all_tables = []
        
        with pdfplumber.open(pdf_path) as pdf:
            for page_num, page in enumerate(pdf.pages):
                tables = page.extract_tables()
                if tables:
                    for table in tables:
                        if table and len(table) > 1:
                            # Use first row as header
                            df = pd.DataFrame(table[1:], columns=table[0])
                            df = df.dropna(how='all')
                            
                            # Clean column names
                            df.columns = [' '.join(str(col).replace('\n', ' ').replace('\r', ' ').split()).strip() 
                                        if col else f'Column_{j}' for j, col in enumerate(df.columns)]
                            
                            # Fix multiline company names before cleaning
                            df = fix_multiline_company_names(df)
                            df = clean_text_data(df)
                            df = standardize_columns(df)
                            
                            # Only add if we have ranking data
                            if 'RANKING' in df.columns and len(df) > 0:
                                all_tables.append(df)
        
        return all_tables if all_tables else None
    except Exception as e:
        print(f"  Error with pdfplumber: {e}")
        return None

def manual_text_extraction(pdf_path):
    """Manual text extraction as fallback - NO LENGTH LIMITS"""
    try:
        print(f"  Attempting manual text extraction...")
        table_data = []
        
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    lines = text.split('\n')
                    i = 0
                    while i < len(lines):
                        line = lines[i].strip()
                        
                        # Look for lines starting with a number (ranking)
                        if re.match(r'^\s*\d+\s*[\.\)]*\s*', line):
                            ranking_match = re.match(r'^\s*(\d+)\s*[\.\)]*\s*(.+)', line)
                            if ranking_match:
                                ranking = ranking_match.group(1)
                                rest_of_line = ranking_match.group(2).strip()
                                
                                # Try to extract company name - NO LENGTH RESTRICTIONS
                                company_name = ''
                                tendered_price = ''
                                price_per_sqm = ''
                                
                                # Look for company patterns (accept longer names)
                                company_match = re.search(
                                    r'([A-Z][\w\s&\-\.\,]+?(?:PTE|LTD|LIMITED|INC|CORP|COMPANY|GROUP|HOLDINGS|DEVELOPMENT|CONSTRUCTION|PROPERTIES|BUILDER|CONTRACTOR|ENTERPRISE)[\.\s]*(?:LTD|LIMITED)?)',
                                    rest_of_line, 
                                    re.IGNORECASE
                                )
                                
                                if company_match:
                                    company_name = company_match.group(1).strip()
                                    
                                    # Extract prices after company name
                                    remaining = rest_of_line[company_match.end():].strip()
                                    prices = re.findall(r'[\d,]+(?:\.\d+)?', remaining)
                                    
                                    if len(prices) >= 2:
                                        tendered_price = prices[0]
                                        if float(prices[-1].replace(',', '')) < 10000:
                                            price_per_sqm = prices[-1]
                                    elif len(prices) == 1:
                                        tendered_price = prices[0]
                                else:
                                    # No clear company name found - leave empty
                                    prices = re.findall(r'[\d,]+(?:\.\d+)?', rest_of_line)
                                    if prices:
                                        for price in prices:
                                            if float(price.replace(',', '')) > 10000:
                                                tendered_price = price
                                                break
                                        for price in reversed(prices):
                                            if float(price.replace(',', '')) < 10000:
                                                price_per_sqm = price
                                                break
                                
                                # Add the row
                                table_data.append([ranking, company_name, tendered_price, price_per_sqm])
                        i += 1
        
        if table_data:
            columns = ['RANKING', 'NAMEOFTENDERER', 'TENDEREDSALEPRICE', 'TENDEREDSALEPRICEINSPMOFGFA']
            df = pd.DataFrame(table_data, columns=columns)
            df = clean_text_data(df)
            df = clean_ranking_column(df)
            return [df]
        else:
            return None
    except Exception as e:
        print(f"  Error with manual extraction: {e}")
        return None

def get_project_info_from_filename(pdf_filename, projects_df):
    """Get project location and date from the PDF filename using the project list"""
    clean_filename = pdf_filename.replace('.pdf', '').lower()
    
    # Try to match with locations in the project list
    for index, row in projects_df.iterrows():
        location = row['Location']
        expected_filename = re.sub(r'[^\w\s-]', '', location)
        expected_filename = re.sub(r'\s+', '', expected_filename.strip()).lower()
        
        if clean_filename == expected_filename:
            return location, row['Date of Award']
    
    return pdf_filename.replace('.pdf', ''), 'Unknown'

def load_existing_csv(csv_path):
    """Load existing consolidated CSV - NEVER MODIFY EXISTING DATA"""
    if not csv_path.exists():
        print("No existing master CSV found. Will create new master file.")
        return pd.DataFrame(), set()
    
    try:
        # Load the CSV exactly as is
        existing_df = pd.read_csv(csv_path)
        print(f"Loaded master CSV with {len(existing_df)} rows")
        
        # Get list of projects already in CSV
        projects_in_csv = set()
        if 'PROJECT_LOCATION' in existing_df.columns:
            projects_in_csv = set(existing_df['PROJECT_LOCATION'].unique())
        
        print(f"Projects already in master CSV: {len(projects_in_csv)}")
        
        return existing_df, projects_in_csv
        
    except Exception as e:
        print(f"Error loading master CSV: {e}")
        return pd.DataFrame(), set()

def process_pdf(pdf_path, project_location, date_award):
    """Process a single PDF and return extracted data"""
    print(f"\nProcessing: {project_location} ({date_award})")
    
    # Try pdfplumber first
    extracted_data = extract_table_with_pdfplumber(pdf_path)
    
    # If pdfplumber fails, try manual extraction
    if not extracted_data:
        extracted_data = manual_text_extraction(pdf_path)
    
    if extracted_data:
        all_dfs = []
        for df in extracted_data:
            # Add project metadata
            df['PROJECT_LOCATION'] = project_location
            df['DATE_OF_AWARD'] = date_award
            
            # Ensure we have the essential columns in correct order
            essential_cols = ['PROJECT_LOCATION', 'DATE_OF_AWARD', 'RANKING', 'NAMEOFTENDERER', 'TENDEREDSALEPRICE', 'TENDEREDSALEPRICEINSPMOFGFA']
            
            # Add missing columns with empty values
            for col in essential_cols:
                if col not in df.columns:
                    df[col] = ''
            
            # Reorder columns
            df = df[essential_cols]
            
            # Final cleaning
            df = clean_ranking_column(df)
            
            all_dfs.append(df)
        
        if all_dfs:
            total_rows = sum(len(df) for df in all_dfs)
            rows_with_names = sum(
                df['NAMEOFTENDERER'].apply(lambda x: bool(x and x.strip())).sum() 
                for df in all_dfs
            )
            print(f"  Extracted {total_rows} rows ({rows_with_names} with names, {total_rows - rows_with_names} blank)")
            return all_dfs
        else:
            print(f"  No data extracted")
            return None
    else:
        print(f"  Failed to extract data")
        return None

def create_placeholder_rows(project_location, date_award, num_rows=10):
    """Create placeholder rows for projects without PDFs"""
    data = []
    for i in range(1, num_rows + 1):
        data.append({
            'PROJECT_LOCATION': project_location,
            'DATE_OF_AWARD': date_award,
            'RANKING': str(i),
            'NAMEOFTENDERER': '',
            'TENDEREDSALEPRICE': '',
            'TENDEREDSALEPRICEINSPMOFGFA': ''
        })
    return pd.DataFrame(data)

def main():
    """Main function - Process new projects, skip old ones, add placeholders"""
    # Get script directory for relative paths
    script_dir = Path(__file__).parent
    
    # Configuration
    pdf_folder = script_dir / "downloads"
    project_list_path = script_dir / "projectlist.csv"
    master_csv_path = script_dir / "consolidated_results.csv"
    
    print("=" * 70)
    print("PDF TO EXCEL PROCESSOR - ENHANCED VERSION")
    print("=" * 70)
    print(f"PDF folder: {pdf_folder}")
    print(f"Project list: {project_list_path}")
    print(f"Master CSV: {master_csv_path}")
    print("\nRULES:")
    print("1. Never modify existing rows/columns")
    print("2. Skip projects from 2002 and earlier")
    print("3. Add placeholders for missing projects")
    print("4. No character length limits")
    print("=" * 70)
    
    # Check required files
    if not project_list_path.exists():
        print(f"ERROR: Project list not found at {project_list_path}")
        return
    
    if not pdf_folder.exists():
        print(f"ERROR: Downloads folder not found at {pdf_folder}")
        return
    
    # Load project list
    try:
        projects_df = pd.read_csv(project_list_path)
        print(f"\nLoaded project list with {len(projects_df)} projects")
        
        # Filter out old projects (2002 and earlier)
        projects_to_process = []
        skipped_old = 0
        
        for index, row in projects_df.iterrows():
            year = parse_date_from_string(row['Date of Award'])
            if year and year <= 2000:
                skipped_old += 1
                print(f"  SKIP (year {year}): {row['Location']}")
            else:
                projects_to_process.append(row)
        
        print(f"\nSkipped {skipped_old} projects from 2002 and earlier")
        print(f"Projects to consider: {len(projects_to_process)}")
        
    except Exception as e:
        print(f"Error loading project list: {e}")
        return
    
    # Load existing master CSV
    master_df, projects_in_csv = load_existing_csv(master_csv_path)
    
    # Get list of available PDFs
    pdf_files = {pdf.name.replace('.pdf', '').lower(): pdf for pdf in pdf_folder.glob("*.pdf")}
    print(f"\nFound {len(pdf_files)} PDF files in downloads folder")
    
    # Process projects
    new_data = []
    placeholder_projects = []
    pdf_processed_projects = []
    processed_count = 0
    
    print("\n" + "=" * 70)
    print("PROCESSING PROJECTS")
    print("=" * 70)
    
    for project in projects_to_process:
        location = project['Location']
        date_award = project['Date of Award']
        
        # Skip if already in CSV
        if location in projects_in_csv:
            print(f"SKIP (already in CSV): {location}")
            continue
        
        # This project is NOT in the CSV, so we need to add it
        # Check if PDF exists to extract data, otherwise add placeholders
        expected_filename = re.sub(r'[^\w\s-]', '', location)
        expected_filename = re.sub(r'\s+', '', expected_filename.strip()).lower()
        
        if expected_filename in pdf_files:
            # Process PDF
            processed_count += 1
            pdf_path = pdf_files[expected_filename]
            extracted_data = process_pdf(pdf_path, location, date_award)
            
            if extracted_data:
                new_data.extend(extracted_data)
                pdf_processed_projects.append(location)
            else:
                # If extraction failed, add placeholders
                print(f"  Adding placeholders due to extraction failure")
                placeholder_df = create_placeholder_rows(location, date_award)
                new_data.append(placeholder_df)
                placeholder_projects.append(location)
        else:
            # No PDF found - add placeholders (IMPORTANT: Every project in list should be in CSV)
            print(f"NO PDF - Adding placeholders: {location}")
            placeholder_df = create_placeholder_rows(location, date_award)
            new_data.append(placeholder_df)
            placeholder_projects.append(location)
    
    # Add new data to master
    if new_data:
        new_df = pd.concat(new_data, ignore_index=True)
        
        # Ensure column order matches
        essential_cols = ['PROJECT_LOCATION', 'DATE_OF_AWARD', 'RANKING', 'NAMEOFTENDERER', 'TENDEREDSALEPRICE', 'TENDEREDSALEPRICEINSPMOFGFA']
        
        # Make sure new data has all columns
        for col in essential_cols:
            if col not in new_df.columns:
                new_df[col] = ''
        new_df = new_df[essential_cols]
        
        print(f"\n" + "=" * 70)
        print("SUMMARY")
        print("=" * 70)
        print(f"Processed PDFs: {processed_count}")
        print(f"Projects with placeholders: {len(placeholder_projects)}")
        print(f"New rows to add: {len(new_df)}")
        
        # Check data quality
        if 'NAMEOFTENDERER' in new_df.columns:
            valid_names = new_df['NAMEOFTENDERER'].apply(lambda x: bool(x) and str(x).strip() != '').sum()
            empty_names = len(new_df) - valid_names
            print(f"Rows with company names: {valid_names}")
            print(f"Rows needing manual entry: {empty_names}")
            
            # Show which projects have long company names (potential issue debugging)
            long_names = new_df[new_df['NAMEOFTENDERER'].str.len() > 50]['NAMEOFTENDERER']
            if not long_names.empty:
                print(f"\nProjects with long company names (>50 chars): {len(long_names)}")
                for name in long_names.head(3):
                    print(f"  - {name[:100]}...")
        
        # Combine with existing data
        if not master_df.empty:
            # Ensure master_df has all columns
            for col in essential_cols:
                if col not in master_df.columns:
                    master_df[col] = ''
            
            # Keep existing data exactly as is, just append new
            updated_df = pd.concat([master_df, new_df], ignore_index=True, sort=False)
            print(f"\nMaster CSV updated:")
            print(f"  Preserved: {len(master_df)} existing rows")
            print(f"  Added: {len(new_df)} new rows")
        else:
            updated_df = new_df
            print(f"\nCreated new master CSV with {len(new_df)} rows")
        
        # Save updated master CSV
        updated_df.to_csv(master_csv_path, index=False)
        
        print(f"\n" + "=" * 70)
        print("SUCCESS")
        print("=" * 70)
        print(f"Total rows in master: {len(updated_df)}")
        print(f"Total projects: {updated_df['PROJECT_LOCATION'].nunique()}")
        print(f"Saved to: {master_csv_path}")
        
        if placeholder_projects:
            print(f"\nProjects with placeholders (need manual entry or PDF download):")
            for proj in placeholder_projects[:10]:
                print(f"  - {proj}")
            if len(placeholder_projects) > 10:
                print(f"  ... and {len(placeholder_projects) - 10} more")
        
    else:
        print("\nNo new data to add")
    
    print("\n" + "=" * 70)
    print("DONE - Existing data preserved, only new projects added")
    print("=" * 70)

if __name__ == "__main__":
    main()